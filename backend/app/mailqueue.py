"""File d'envoi des e-mails des classes virtuelles et des salles de réunions.

Principe
- Chaque envoi groupé (invitations d'une réunion, convocations d'une session, affectations…) est un lot
  (EnvoiLot) de messages (EnvoiMessage) enregistrés en base avec leur contenu complet. La base fait foi :
  état de chaque message, essais, erreurs, progression du lot.
- La file ne transporte que des numéros de messages. Avec Redis (MEET_REDIS_URL) : deux flux Redis
  (urgent puis normal) lus par un groupe de consommateurs, un ensemble trié pour les réessais différés,
  et le service « worker » (python -m app.worker) qui envoie. Sans Redis : la même file en mémoire,
  traitée par un fil d'exécution de l'API (les messages non envoyés repartent au redémarrage).
- Urgent : démarrage, rappel, annulation. Normal : invitations, inscriptions, modifications, affectations.
- Débit limité vers le serveur SMTP (file_envoi.debit_par_minute, 20 par défaut) ; 3 essais espacés
  de 2, 10 puis 30 minutes ; un message déjà envoyé n'est jamais renvoyé (état en base + verrou).
- Un lot se met en pause, reprend, s'annule (messages pas encore partis) ; ses échecs se relancent.
- Envoi programmé : le lot attend (« planifie ») jusqu'à son heure ; la boucle périodique de l'API le
  lance (lancer_planifies). Le contenu d'un lot de classe (modele) est recalculé au départ, pour que
  l'e-mail donne les sessions à jour.
"""

from __future__ import annotations

import heapq
import logging
import os
import socket
import threading
import time
from collections import deque
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import event, select

from . import email_templates as T
from .config import get_settings
from .db import (
    ClasseApprenant,
    EnvoiLot,
    EnvoiMessage,
    RoomInvite,
    SessionLocal,
    utcnow,
)

log = logging.getLogger("meet.file")

URGENT, NORMAL = "urgent", "normal"
FLUX = {URGENT: "meet:mail:urgent", NORMAL: "meet:mail:normal"}
RETARD = "meet:mail:retard"          # ensemble trié : « priorite:id » -> heure du prochain essai
GROUPE = "envoi"
INACTIF_MS = 5 * 60 * 1000           # message pris par un worker arrêté : repris au bout de 5 minutes
INLINE = False                       # tests : traiter chaque message dès sa publication


@dataclass
class Courrier:
    """Un e-mail à mettre en file. cible : « invite:<id> » ou « apprenant:<id> », marqué « notifié » à l'envoi."""
    to: str
    nom: str
    email: T.Email
    ics: tuple[str, str] | None = None
    cible: str = ""


class LotEnCours(Exception):
    """Un envoi du même type est déjà en cours pour cette classe ou cette salle de réunion."""


# --- Mise en file ----------------------------------------------------------------------

def envoyer_lot(db, libelle: str, courriers: list[Courrier], *, classe_id: int | None = None,
                room_id: int | None = None, par: int | None = None, priorite: str = NORMAL,
                exclusif: bool = False, planifie_at=None, modele: str = "") -> EnvoiLot:
    """Enregistre le lot dans la session db ; la mise en file a lieu après db.commit()
    (ou à planifie_at, heure UTC sans fuseau, pour un envoi programmé)."""
    if exclusif:
        q = select(EnvoiLot).where(EnvoiLot.etat.in_(("en_cours", "pause")), EnvoiLot.libelle == libelle)
        q = q.where(EnvoiLot.classe_id == classe_id) if classe_id else q.where(EnvoiLot.room_id == room_id)
        if db.scalar(q.limit(1)):
            raise LotEnCours(libelle)
    lot = EnvoiLot(libelle=libelle[:200], classe_id=classe_id, room_id=room_id, cree_par=par, priorite=priorite,
                   planifie_at=planifie_at, modele=modele, etat="planifie" if planifie_at else "en_cours")
    for c in courriers:
        lot.messages.append(EnvoiMessage(
            destinataire=c.to, nom=(c.nom or "")[:160], sujet=c.email.sujet[:300], texte=T.text(c.email),
            html=T.html(c.email), ics=c.ics[0] if c.ics else None, ics_methode=c.ics[1] if c.ics else None,
            cible=c.cible[:40]))
    if not courriers:
        lot.etat, lot.fin_at = "termine", utcnow()
    db.add(lot)
    db.flush()
    ids = [m.id for m in lot.messages]
    if ids and not planifie_at:
        event.listen(db, "after_commit", lambda _s: publier(ids, priorite), once=True)
    log.info("Lot %s « %s » : %s e-mail(s) %s (%s)", lot.id, libelle, len(ids),
             f"programmé(s) pour {planifie_at:%Y-%m-%d %H:%M} UTC" if planifie_at else "en file", priorite)
    return lot


def lancer(db, lot: EnvoiLot) -> int:
    """Fait partir un lot programmé (à son heure, ou tout de suite) ; renvoie le nombre d'e-mails en file."""
    if lot.etat != "planifie":
        return 0
    if lot.modele:
        from .notify import rafraichir_lot
        rafraichir_lot(db, lot)  # sessions et liens à jour au moment du départ
    lot.etat, lot.planifie_at = "en_cours", None
    ids = [m.id for m in lot.messages if m.statut == "file"]
    _cloturer(db, lot)
    if ids:
        event.listen(db, "after_commit", lambda _s: publier(ids, lot.priorite), once=True)
    log.info("Lot programmé %s « %s » lancé : %s e-mail(s)", lot.id, lot.libelle, len(ids))
    return len(ids)


def lancer_planifies() -> int:
    """Boucle périodique de l'API : lance les lots programmés arrivés à leur heure."""
    db = SessionLocal()
    try:
        dus = db.scalars(select(EnvoiLot).where(EnvoiLot.etat == "planifie", EnvoiLot.planifie_at <= utcnow())).all()
        n = 0
        for lot in dus:
            n += lancer(db, lot)
            db.commit()
        return n
    finally:
        db.close()


def publier(ids: list[int], priorite: str = NORMAL, delai_s: float = 0) -> None:
    backend().publier(ids, priorite, delai_s)


# --- Traitement d'un message (commun aux deux files) ----------------------------------------

def traiter(msg_id: int, verrou=lambda _id: True, debit=lambda: None) -> float | None:
    """Envoie un message. Renvoie un délai (secondes) s'il faut le reprendre plus tard, sinon None."""
    from . import mailer
    db = SessionLocal()
    try:
        m = db.get(EnvoiMessage, msg_id)
        if not m or m.statut in ("envoye", "echec", "annule"):
            return None  # déjà traité (copie en double dans la file) : rien à faire
        lot = m.lot
        if lot.etat == "planifie":
            return None  # copie en avance : le lot sera mis en file à son heure
        if lot.etat == "annule":
            m.statut = "annule"
            _cloturer(db, lot)
            db.commit()
            return None
        if lot.etat == "pause":
            return 15.0
        now = utcnow()
        if m.prochain_essai and m.prochain_essai > now + timedelta(seconds=5):
            return (m.prochain_essai - now).total_seconds()  # un réessai est déjà prévu à cette heure
        if not verrou(m.id):
            return None  # un autre worker l'envoie en ce moment
        debit()
        m.statut, m.essais = "cours", m.essais + 1
        db.commit()
        try:
            mailer._send(m.destinataire, m.sujet, m.texte, (m.ics, m.ics_methode) if m.ics else None, html=m.html)
        except Exception as e:  # noqa: BLE001 — l'erreur est gardée sur le message et réessayée
            cfg = get_settings().file_envoi
            m.erreur = f"{type(e).__name__}: {e}"[:300]
            if m.essais < max(1, cfg.essais):
                delais = cfg.delais_minutes or [2]
                attente = 60 * delais[min(m.essais - 1, len(delais) - 1)]
                m.statut, m.prochain_essai = "file", utcnow() + timedelta(seconds=attente)
                log.warning("E-mail %s vers %s en échec (essai %s), nouvel essai dans %s min : %s",
                            m.id, m.destinataire, m.essais, attente // 60, e)
                db.commit()
                return float(attente)
            m.statut = "echec"
            log.error("E-mail %s vers %s abandonné après %s essais : %s", m.id, m.destinataire, m.essais, e)
        else:
            m.statut, m.envoye_at, m.prochain_essai, m.erreur = "envoye", utcnow(), None, ""
            _marquer_cible(db, m.cible)
        _cloturer(db, lot)
        db.commit()
        return None
    finally:
        db.close()


def _marquer_cible(db, cible: str) -> None:
    kind, _, ident = cible.partition(":")
    model = {"invite": RoomInvite, "apprenant": ClasseApprenant}.get(kind)
    if model and ident.isdigit():
        obj = db.get(model, int(ident))
        if obj:
            obj.notifie_at = utcnow()


def _cloturer(db, lot: EnvoiLot) -> None:
    db.flush()
    if lot.etat in ("en_cours", "annule") and not any(x.statut in ("file", "cours") for x in lot.messages):
        lot.etat = "termine" if lot.etat == "en_cours" else "annule"
        lot.fin_at = utcnow()


def a_reprendre() -> list[tuple[int, str, float]]:
    """Messages restés « en file » ou « en cours » (arrêt de l'API ou du worker) : (id, priorité, délai)."""
    db = SessionLocal()
    try:
        now = utcnow()
        rows = db.execute(select(EnvoiMessage.id, EnvoiLot.priorite, EnvoiMessage.prochain_essai)
                          .join(EnvoiLot, EnvoiLot.id == EnvoiMessage.lot_id)
                          .where(EnvoiMessage.statut.in_(("file", "cours")), EnvoiLot.etat.in_(("en_cours", "pause")))).all()
        return [(i, p, max(0.0, (pe - now).total_seconds()) if pe else 0.0) for i, p, pe in rows]
    finally:
        db.close()


# --- File en mémoire (sans Redis) ------------------------------------------------------------

class FileMemoire:
    def __init__(self):
        self._tas: list[tuple[float, int, int, int]] = []  # (échéance, rang de priorité, ordre, id)
        self._cond = threading.Condition()
        self._ordre = 0
        self._occupe = False
        self._fil: threading.Thread | None = None
        self._envois: deque[float] = deque()
        self._suspendue = False  # maintenance (et tests) : la file garde ses messages sans les envoyer

    def suspendre(self):
        with self._cond:
            self._suspendue = True

    def relancer(self):
        with self._cond:
            self._suspendue = False
            self._cond.notify_all()

    def publier(self, ids, priorite, delai_s=0):
        if INLINE:  # tests : un essai tout de suite ; un réessai reste prévu en base (prochain_essai)
            if delai_s <= 0:
                for i in ids:
                    traiter(i, debit=self._debit)
            return
        with self._cond:
            due = time.monotonic() + delai_s
            for i in ids:
                self._ordre += 1
                heapq.heappush(self._tas, (due, 0 if priorite == URGENT else 1, self._ordre, i))
            self._demarrer()
            self._cond.notify()

    def _demarrer(self):
        if self._fil is None or not self._fil.is_alive():
            self._fil = threading.Thread(target=self._boucle, name="file-envoi", daemon=True)
            self._fil.start()

    def _prochain(self):
        """Le message dû le plus prioritaire (urgent avant normal, puis ordre d'arrivée)."""
        now = time.monotonic()
        if self._suspendue:
            return None, 0.2
        dus = [x for x in self._tas if x[0] <= now]
        if not dus:
            return None, (min(x[0] for x in self._tas) - now) if self._tas else None
        x = min(dus, key=lambda y: (y[1], y[2]))
        self._tas.remove(x)
        heapq.heapify(self._tas)
        return x, None

    def _boucle(self):
        while True:
            with self._cond:
                x, attente = self._prochain()
                while x is None:
                    self._occupe = False
                    self._cond.notify_all()
                    self._cond.wait(timeout=attente if attente is not None else 30)
                    x, attente = self._prochain()
                self._occupe = True
            try:
                delai = traiter(x[3], debit=self._debit)
            except Exception:
                log.exception("File d'envoi : message %s", x[3])
                delai = 60.0
            if delai is not None:
                self.publier([x[3]], URGENT if x[1] == 0 else NORMAL, delai)

    def _debit(self):
        s = get_settings()
        limite = s.file_envoi.debit_par_minute
        if not s.smtp.enabled or limite <= 0:
            return
        while True:
            now = time.monotonic()
            while self._envois and self._envois[0] <= now - 60:
                self._envois.popleft()
            if len(self._envois) < limite:
                self._envois.append(now)
                return
            time.sleep(max(0.05, self._envois[0] + 60 - now))

    def attendre(self, timeout: float = 10) -> bool:
        """Attend que la file soit vide (messages dus) : tests et outils."""
        fin = time.monotonic() + timeout
        with self._cond:
            while self._occupe or (not self._suspendue and any(x[0] <= time.monotonic() for x in self._tas)):
                reste = fin - time.monotonic()
                if reste <= 0:
                    return False
                self._cond.wait(timeout=min(reste, 0.1))
        return True


# --- File Redis ----------------------------------------------------------------------

class FileRedis:
    def __init__(self, url: str, client=None):
        import redis
        self.r = client or redis.Redis.from_url(url, decode_responses=True)
        self.consommateur = f"{socket.gethostname()}-{os.getpid()}"
        for flux in FLUX.values():
            try:
                self.r.xgroup_create(flux, GROUPE, id="0", mkstream=True)
            except redis.ResponseError as e:
                if "BUSYGROUP" not in str(e):
                    raise

    def publier(self, ids, priorite, delai_s=0):
        if delai_s > 0:
            echeance = time.time() + delai_s
            self.r.zadd(RETARD, {f"{priorite}:{i}": echeance for i in ids})
            return
        pipe = self.r.pipeline()
        for i in ids:
            pipe.xadd(FLUX[priorite], {"id": str(i)}, maxlen=100000, approximate=True)
        pipe.execute()

    def verrou(self, msg_id: int) -> bool:
        return bool(self.r.set(f"meet:mail:verrou:{msg_id}", self.consommateur, nx=True, ex=600))

    def liberer(self, msg_id: int) -> None:
        self.r.delete(f"meet:mail:verrou:{msg_id}")

    def debit(self) -> None:
        s = get_settings()
        limite = s.file_envoi.debit_par_minute
        if not s.smtp.enabled or limite <= 0:
            return
        while True:
            minute = int(time.time() // 60)
            cle = f"meet:mail:debit:{minute}"
            n = self.r.incr(cle)
            if n == 1:
                self.r.expire(cle, 120)
            if n <= limite:
                return
            time.sleep(max(0.2, (minute + 1) * 60 - time.time()))

    def deplacer_dus(self) -> int:
        """Réessais arrivés à échéance : de l'ensemble trié vers leur flux."""
        dus = self.r.zrangebyscore(RETARD, "-inf", time.time(), start=0, num=500)
        n = 0
        for membre in dus:
            if self.r.zrem(RETARD, membre):  # un seul worker le déplace
                prio, _, i = membre.partition(":")
                self.r.xadd(FLUX.get(prio, FLUX[NORMAL]), {"id": i})
                n += 1
        return n

    def _lire(self, bloquer_ms: int):
        """Messages à traiter, urgents d'abord : repris d'un worker arrêté, puis nouveaux."""
        for prio in (URGENT, NORMAL):
            res = self.r.xautoclaim(FLUX[prio], GROUPE, self.consommateur, min_idle_time=INACTIF_MS,
                                    start_id="0-0", count=10)
            repris = res[1] if res else []
            if repris:
                return [(prio, eid, champs) for eid, champs in repris if champs]
        res = self.r.xreadgroup(GROUPE, self.consommateur, {FLUX[URGENT]: ">"}, count=5)
        if not res:
            res = self.r.xreadgroup(GROUPE, self.consommateur, {FLUX[URGENT]: ">", FLUX[NORMAL]: ">"},
                                    count=5, block=bloquer_ms)
        out = []
        for flux, entrees in res or []:
            prio = URGENT if flux == FLUX[URGENT] else NORMAL
            out += [(prio, eid, champs) for eid, champs in entrees]
        out.sort(key=lambda x: x[0] != URGENT)
        return out

    def tour(self, bloquer_ms: int = 2000) -> int:
        """Un passage du worker ; renvoie le nombre de messages traités."""
        self.deplacer_dus()
        n = 0
        for prio, eid, champs in self._lire(bloquer_ms):
            i = int(champs.get("id", 0))
            try:
                delai = traiter(i, verrou=self.verrou, debit=self.debit)
            except Exception:
                log.exception("File d'envoi : message %s", i)
                delai = 60.0
            finally:
                self.liberer(i)
            if delai is not None:
                self.publier([i], prio, delai)
            self.r.xack(FLUX[prio], GROUPE, eid)
            self.r.xdel(FLUX[prio], eid)
            n += 1
        return n

    def boucle(self, arret: threading.Event | None = None) -> None:
        log.info("Worker de la file d'envoi « %s » démarré", self.consommateur)
        while not (arret and arret.is_set()):
            try:
                self.tour()
            except Exception:
                log.exception("File d'envoi : Redis injoignable, nouvel essai dans 5 s")
                time.sleep(5)


_backend = None
_lock = threading.Lock()


def backend():
    global _backend
    with _lock:
        if _backend is None:
            url = get_settings().redis_url
            _backend = FileRedis(url) if url else FileMemoire()
        return _backend


def reinitialiser() -> None:
    """Tests : oublie la file courante."""
    global _backend
    _backend = None


def reprendre() -> int:
    """Au démarrage : remet en file les messages non envoyés (sans Redis, la file en mémoire est perdue)."""
    todo = a_reprendre()
    for i, prio, delai in todo:
        publier([i], prio, delai)
    if todo:
        log.info("File d'envoi : %s message(s) remis en file", len(todo))
    return len(todo)


# --- Progression et actions sur un lot ----------------------------------------------------

def _ref_classe(lot: EnvoiLot) -> str | None:
    """Référence publique de la classe d'un lot (le numéro interne n'est pas montré)."""
    if not lot.classe_id:
        return None
    from sqlalchemy.orm import object_session

    from .db import Classe
    db = object_session(lot)
    c = db.get(Classe, lot.classe_id) if db else None
    return c.ref if c else None


def _ref_salle(lot: EnvoiLot) -> str | None:
    if not lot.room_id:
        return None
    from sqlalchemy.orm import object_session

    from .db import Room
    db = object_session(lot)
    r = db.get(Room, lot.room_id) if db else None
    return r.ref if r else None


def lot_out(lot: EnvoiLot, *, details: bool = True) -> dict:
    from .common import iso
    ms = lot.messages
    compte = {k: sum(1 for m in ms if m.statut == k) for k in ("file", "cours", "envoye", "echec", "annule")}
    total = len(ms)
    faits = compte["envoye"] + compte["echec"] + compte["annule"]
    debit = get_settings().file_envoi.debit_par_minute
    reste = compte["file"] + compte["cours"]
    out = {"id": lot.id, "libelle": lot.libelle, "etat": lot.etat, "priorite": lot.priorite,
           "classe_id": _ref_classe(lot), "room_id": _ref_salle(lot), "cree_le": iso(lot.created_at), "fini_le": iso(lot.fin_at),
           "planifie_le": iso(lot.planifie_at), "modele": lot.modele,
           "total": total, "envoyes": compte["envoye"], "echecs": compte["echec"], "annules": compte["annule"],
           "en_file": compte["file"], "en_cours": compte["cours"],
           "reessais": sum(1 for m in ms if m.statut == "file" and m.essais > 0),
           "pourcentage": round(100 * faits / total) if total else 100,
           "reste_s": round(60 * reste / debit) if debit > 0 and reste and lot.etat == "en_cours" else 0}
    if lot.etat == "planifie":
        out["pourcentage"] = 0
    if details:
        out["messages"] = [{"id": m.id, "destinataire": m.destinataire, "nom": m.nom, "sujet": m.sujet,
                            "statut": m.statut, "essais": m.essais, "envoye_le": iso(m.envoye_at),
                            "prochain_essai": iso(m.prochain_essai), "erreur": m.erreur} for m in ms]
    return out


def pause(db, lot: EnvoiLot) -> None:
    if lot.etat == "en_cours":
        lot.etat = "pause"


def reprendre_lot(db, lot: EnvoiLot) -> None:
    if lot.etat == "pause":
        lot.etat = "en_cours"
        ids = [m.id for m in lot.messages if m.statut in ("file", "cours")]
        event.listen(db, "after_commit", lambda _s: publier(ids, lot.priorite), once=True)


def annuler(db, lot: EnvoiLot) -> int:
    """Annule les messages pas encore partis ; renvoie leur nombre."""
    if lot.etat not in ("en_cours", "pause", "planifie"):
        return 0
    n = 0
    for m in lot.messages:
        if m.statut == "file":
            m.statut, n = "annule", n + 1
    lot.etat = "annule"
    _cloturer(db, lot)
    return n


def relancer_echecs(db, lot: EnvoiLot) -> int:
    ids = []
    for m in lot.messages:
        if m.statut == "echec":
            m.statut, m.essais, m.prochain_essai = "file", 0, None
            ids.append(m.id)
    if ids:
        lot.etat, lot.fin_at = "en_cours", None
        event.listen(db, "after_commit", lambda _s: publier(ids, lot.priorite), once=True)
    return len(ids)
