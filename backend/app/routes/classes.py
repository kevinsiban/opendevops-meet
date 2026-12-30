"""Classes virtuelles : formateurs, apprenants, sessions, émargement, supports et rediffusions.

- Une classe est créée par un formateur ou un administrateur ; ses co-formateurs la gèrent aussi.
- Chaque session est une salle de réunion (Room, classe_id) : démarrage, participation, modération, enregistrement
  et présences passent par les routes des salles de réunions, avec les droits de la classe (voir security.py).
- Chaque apprenant reçoit un lien personnel (/c/…) : pas de compte Meet à créer. Pour entrer dans une
  session démarrée, il donne le code d'accès de la session (dans ses e-mails) et entre aussitôt ; sans le
  code, il demande l'accès et attend qu'un formateur l'admette (salle d'attente). Sa présence est comptée
  à son nom. Un apprenant qui a un compte Meet peut aussi passer par « Mes classes ».
- Émargement : présent à partir du seuil de la classe (75 % par défaut) de la durée réelle de la
  session, reconnexions cumulées ; partiel en dessous ; absent sans connexion. Le formateur corrige.
- Rediffusion : chaque enregistrement se télécharge par les apprenants pendant la durée de
  conservation (7 jours au plus), puis le fichier est supprimé (voir recordings.py).
"""

from __future__ import annotations

import csv
import hmac
import io
import logging
import re
import time
from datetime import datetime
from pathlib import Path

from fastapi import (APIRouter, BackgroundTasks, Depends, Form, HTTPException,
                     UploadFile)
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import active_meeting, get_runtime, iso, parse_dt, room_out, room_status, seance_numero
from ..config import get_settings
from ..db import (Classe, ClasseApprenant, ClasseFormateur, ClasseGroupe, ClasseSupport,
                  PresenceCorrection, Recording, Room, SessionLocal, User, get_db, log_event, utcnow)
from .. import affectation as AF
from ..effacement import effacer_seance
from ..livekit_client import get_livekit, make_token
from ..notify import notify_classe, notify_room
from ..security import current_user, is_trainer, learner_of, require_trainer
from . import arriere_plans

router = APIRouter(prefix="/api", tags=["classes"])
log = logging.getLogger("meet.classes")

MAX_SUPPORT = 50 * 1024 * 1024
STATUTS = ("present", "partiel", "absent")


# Modèles d'entrée -------------------------------------------------------------------

class ApprenantIn(BaseModel):
    email: EmailStr
    nom: str = Field("", max_length=160)
    organisation: str = Field("", max_length=160)
    groupe_id: int | None = None


class SeanceIn(BaseModel):
    debut: str
    duree_min: int = Field(180, ge=15, le=24 * 60)
    titre: str = Field("", max_length=200)
    groupe_id: int | None = None
    places: int | None = Field(None, ge=1, le=1000)


class ClasseIn(BaseModel):
    nom: str = Field(min_length=2, max_length=160)
    description: str = ""
    seuil_presence: int = Field(75, ge=10, le=100)
    enregistrement_auto: bool = True
    arriere_plan: str = ""
    formateurs: list[int] = []          # co-formateurs (comptes formateur ou administrateur)
    apprenants: list[ApprenantIn] = []
    seances: list[SeanceIn] = []


class ClassePatch(BaseModel):
    nom: str | None = Field(None, min_length=2, max_length=160)
    description: str | None = None
    seuil_presence: int | None = Field(None, ge=10, le=100)
    enregistrement_auto: bool | None = None
    arriere_plan: str | None = None
    formateurs: list[int] | None = None
    affectation: bool | None = None  # True : passer à l'affectation par session (pas de retour arrière)


class SeancePatch(BaseModel):
    debut: str | None = None
    duree_min: int | None = Field(None, ge=15, le=24 * 60)
    titre: str | None = Field(None, max_length=200)
    groupe_id: int | None = None
    places: int | None = Field(None, ge=0, le=1000)  # 0 : sans limite
    groupe_tous: bool = False                        # True : session ouverte à tous les groupes


class GroupeIn(BaseModel):
    nom: str = Field(min_length=1, max_length=40)
    libelle: str = Field("", max_length=120)


class ApprenantPatch(BaseModel):
    nom: str | None = Field(None, max_length=160)
    organisation: str | None = Field(None, max_length=160)
    groupe_id: int | None = None
    sans_groupe: bool = False


class AffectationIn(BaseModel):
    apprenant_id: int
    room_id: str  # référence publique de la session
    affecte: bool  # True : affecter (ou mettre en attente si complète) ; False : retirer


class AffectationsIn(BaseModel):
    changements: list[AffectationIn] = Field(default_factory=list, max_length=5000)


class EnvoiApprenantsIn(BaseModel):
    apprenant_ids: list[int] = Field(min_length=1, max_length=5000)
    modele: str = "inscription"   # inscription (lien et calendrier) | sessions (liste détaillée)
    quand: str | None = None      # None : tout de suite ; sinon date et heure avec fuseau (ISO 8601)


class LigneImport(BaseModel):
    n: int = 0
    nom: str = Field("", max_length=160)
    email: str = Field("", max_length=200)
    organisation: str = Field("", max_length=160)
    groupe: str = Field("", max_length=40)
    sessions: str = Field("", max_length=200)


class ImportIn(BaseModel):
    lignes: list[LigneImport] = Field(max_length=5000)
    creer_groupes: bool = True
    prevenir: bool = True  # e-mail d'inscription aux nouveaux, et de leurs sessions aux apprenants déjà inscrits


class RejoindreIn(BaseModel):
    code: str = Field("", max_length=20)  # code d'accès de la session ; vide : demander l'accès au formateur


class CorrectionIn(BaseModel):
    statut: str | None = None  # present | partiel | absent ; None : revenir au calcul


# Accès ------------------------------------------------------------------------------

def par_ref(db: Session, ref: str) -> Classe | None:
    """Classe désignée par sa référence publique (jamais par son numéro interne)."""
    return db.scalar(select(Classe).where(Classe.ref == ref)) if ref and len(ref) <= 32 else None


def load_classe(db: Session, classe_id: str) -> Classe:
    c = par_ref(db, classe_id)
    if not c or c.archivee:
        raise HTTPException(404, "Classe introuvable.")
    return c


def peut_supprimer(user: User, c: Classe) -> bool:
    """Suppression définitive : le créateur de la classe ou un administrateur (pas les co-formateurs)."""
    return user.role == "admin" or c.owner_id == user.id


def trainer_classe(db: Session, classe_id: str, user: User) -> Classe:
    c = load_classe(db, classe_id)
    if not is_trainer(user, c):
        raise HTTPException(404, "Classe introuvable.")
    return c


def _seance(db: Session, classe: Classe, room_id: str | int) -> Room:
    """Session de la classe, par sa référence publique (ou son numéro interne, pour un appel du serveur)."""
    r = db.get(Room, room_id) if isinstance(room_id, int) else db.scalar(select(Room).where(Room.ref == room_id))
    if not r or r.classe_id != classe.id or r.annule:
        raise HTTPException(404, "Session introuvable.")
    return r


def by_token(db: Session, token: str) -> ClasseApprenant:
    a = db.scalar(select(ClasseApprenant).where(ClasseApprenant.token == token))
    if not a or a.classe.archivee:
        raise HTTPException(404, "Ce lien n'est pas valable, ou l'inscription a été retirée.")
    return a


# Calculs ----------------------------------------------------------------------------

def seances_actives(classe: Classe) -> list[Room]:
    rs = [r for r in classe.seances if not r.annule]
    rs.sort(key=lambda r: (r.debut is None, r.debut, r.id))
    return rs


def seance_terminee(room: Room) -> bool:
    return bool(room.meetings) and all(m.fin for m in room.meetings)


def _union(intervals: list[tuple[datetime, datetime]]) -> float:
    """Durée totale (secondes) d'intervalles qui peuvent se chevaucher (deux onglets, reconnexions)."""
    total, cur_s, cur_e = 0.0, None, None
    for s, e in sorted(intervals):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += (cur_e - cur_s).total_seconds()
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += (cur_e - cur_s).total_seconds()
    return total


def _identities(db: Session, a: ClasseApprenant) -> set[str]:
    ids = {f"a{a.id}"}
    if a.user_id:
        ids.add(f"u{a.user_id}")
    u = db.scalar(select(User).where(User.email == (a.email or "").lower()))
    if u:
        ids.add(f"u{u.id}")
    return ids


def emargement(db: Session, room: Room) -> dict:
    """Présence de chaque apprenant à une session (durée cumulée, statut calculé ou corrigé)."""
    classe = room.classe
    now = utcnow()
    meetings = list(room.meetings)
    ref = sum(((m.fin or now) - m.debut).total_seconds() for m in meetings) or room.duree_min * 60
    corrections = {c.apprenant_id: c for c in db.scalars(select(PresenceCorrection).where(PresenceCorrection.room_id == room.id))}
    rows = []
    for a in AF.apprenants_de(room):
        ids = _identities(db, a)
        spans = [(p.arrivee, p.depart or now) for m in meetings for p in m.presences if p.identity in ids]
        duree = _union(spans)
        ratio = duree / ref if ref else 0
        calcule = "present" if ratio * 100 >= classe.seuil_presence else ("partiel" if duree > 0 else "absent")
        corr = corrections.get(a.id)
        rows.append({"apprenant_id": a.id, "nom": a.nom or a.email, "email": a.email, "compte": a.user_id is not None,
                     "duree_min": round(duree / 60), "pourcentage": round(ratio * 100) if ref else 0,
                     "statut": corr.statut if corr else calcule, "statut_calcule": calcule, "corrige": corr is not None})
    compte = {s: sum(1 for r in rows if r["statut"] == s) for s in STATUTS}
    return {"seance_id": room.ref, "numero": seance_numero(room), "titre": room.description, "debut": iso(room.debut),
            "duree_reelle_min": round(ref / 60), "seuil": classe.seuil_presence, "termine": seance_terminee(room),
            "en_cours": active_meeting(db, room) is not None, "lignes": rows, **compte}


def _rediffusion(db: Session, room: Room) -> dict | None:
    """Dernier enregistrement d'une session, vu par un apprenant."""
    rec = db.scalar(select(Recording).where(Recording.room_id == room.id, Recording.statut != "echec")
                    .order_by(Recording.id.desc()))
    if not rec:
        return None
    now = utcnow()
    if rec.statut == "en_cours":
        return {"id": rec.id, "etat": "en_cours"}
    if rec.statut == "expire" or (rec.expire_at and rec.expire_at <= now) or not rec.fichier:
        return {"id": rec.id, "etat": "expiree", "expire_le": iso(rec.expire_at)}
    reste = (rec.expire_at - now).total_seconds() / 86400 if rec.expire_at else None
    return {"id": rec.id, "etat": "disponible", "expire_le": iso(rec.expire_at), "taille": rec.taille,
            "jours_restants": max(0, int(reste + 0.999)) if reste is not None else None,
            "duree_min": round((rec.fin - rec.debut).total_seconds() / 60) if rec.fin else None}


def seance_out(db: Session, room: Room, *, formateur: bool) -> dict:
    out = {"id": room.ref, "numero": seance_numero(room), "titre": room.description, "debut": iso(room.debut),
           "duree_min": room.duree_min, "statut": room_status(db, room), "en_cours": active_meeting(db, room) is not None,
           "termine": seance_terminee(room), "rediffusion": _rediffusion(db, room),
           "enregistrement_auto": room.enregistrement_auto, "arriere_plan": room.arriere_plan or ""}
    if formateur:
        if out["rediffusion"] and out["rediffusion"]["etat"] == "disponible":
            # téléchargement direct de l'enregistrement depuis la fiche de la classe (formateurs)
            out["rediffusion"]["lien"] = f"/api/recordings/{out['rediffusion']['id']}/download"
        out["groupe_id"], out["places"] = room.groupe_id, room.places
        out["code_acces"] = room.code_acces  # à donner à un apprenant qui n'a plus son e-mail
        out["affectes"] = AF.occupees(db, room)
    if formateur and out["termine"]:
        e = emargement(db, room)
        out["presents"] = e["present"]
    return out


def _assiduite(db: Session, classe: Classe) -> tuple[dict[int, dict], int | None]:
    """Par apprenant : sessions suivies (présent) sur sessions terminées ; moyenne de la classe en %."""
    faites = [r for r in seances_actives(classe) if seance_terminee(r)]
    par = {a.id: {"suivies": 0, "partielles": 0, "terminees": sum(1 for r in faites if AF.suit(a, r))}
           for a in classe.apprenants}
    taux = []
    for r in faites:
        e = emargement(db, r)
        for ligne in e["lignes"]:
            if ligne["statut"] == "present":
                par[ligne["apprenant_id"]]["suivies"] += 1
            elif ligne["statut"] == "partiel":
                par[ligne["apprenant_id"]]["partielles"] += 1
        if e["lignes"]:
            taux.append(e["present"] / len(e["lignes"]))
    return par, (round(100 * sum(taux) / len(taux)) if taux else None)


def _prochaine(db: Session, classe: Classe, a: ClasseApprenant | None = None) -> Room | None:
    """Prochaine session (ou celle en cours) ; pour un apprenant, parmi les siennes."""
    now = utcnow()
    rs = [r for r in seances_actives(classe) if a is None or AF.suit(a, r)]
    for r in rs:
        if active_meeting(db, r):
            return r
    return next((r for r in rs if not r.meetings and r.debut and r.debut >= now.replace(hour=0, minute=0)), None)


def _ref_room(s: ClasseSupport) -> str | None:
    from sqlalchemy.orm import object_session
    if not s.room_id:
        return None
    db = object_session(s)
    r = db.get(Room, s.room_id) if db else None
    return r.ref if r else None


def _support_out(s: ClasseSupport, url: str) -> dict:
    return {"id": s.id, "nom": s.nom, "type": s.type, "taille": s.taille, "auteur": s.auteur,
            "seance_id": _ref_room(s), "ajoute_le": iso(s.created_at), "lien": url}


def _supports(db: Session, classe: Classe) -> list[ClasseSupport]:
    return db.scalars(select(ClasseSupport).where(ClasseSupport.classe_id == classe.id)
                      .order_by(ClasseSupport.created_at)).all()


def classe_resume(db: Session, c: Classe, user: User) -> dict:
    a = None if is_trainer(user, c) else learner_of(user, c)
    seances = [r for r in seances_actives(c) if a is None or AF.suit(a, r)]
    p = _prochaine(db, c, a)
    return {"id": c.ref, "nom": c.nom, "description": c.description, "formateur": c.owner.nom,
            "role": "formateur" if is_trainer(user, c) else "apprenant", "nb_apprenants": len(c.apprenants),
            "peut_supprimer": peut_supprimer(user, c),
            "nb_seances": len(seances), "nb_terminees": sum(1 for r in seances if seance_terminee(r)),
            "prochaine": seance_out(db, p, formateur=False) if p else None}


def classe_formateur(db: Session, c: Classe, user: User) -> dict:
    s = get_settings()
    par, moyenne = _assiduite(db, c)
    seances = seances_actives(c)
    recs = [x for x in (_rediffusion(db, r) for r in seances) if x and x["etat"] == "disponible"]
    return {
        "id": c.ref, "nom": c.nom, "description": c.description, "role": "formateur",
        "seuil_presence": c.seuil_presence, "enregistrement_auto": c.enregistrement_auto, "arriere_plan": c.arriere_plan,
        "createur": {"id": c.owner.id, "nom": c.owner.nom}, "peut_supprimer": peut_supprimer(user, c),
        "formateurs": [{"id": c.owner.id, "nom": c.owner.nom, "createur": True}]
        + [{"id": f.user.id, "nom": f.user.nom, "createur": False} for f in c.formateurs if f.user_id != c.owner_id],
        "affectation": c.affectation,
        "groupes": [{"id": g.id, "nom": g.nom, "libelle": g.libelle} for g in c.groupes],
        "a_prevenir": sum(1 for a in c.apprenants if a.a_prevenir) if c.affectation else 0,
        "seances": [seance_out(db, r, formateur=True) for r in seances],
        "apprenants": [{"id": a.id, "nom": a.nom, "email": a.email, "compte": a.user_id is not None,
                        "organisation": a.organisation, "groupe_id": a.groupe_id,
                        "nb_sessions": len(AF.sessions_de(a)),
                        "lien": s.link("/c/" + a.token), "notifie": a.notifie_at is not None,
                        "notifie_le": iso(a.notifie_at), "a_prevenir": a.a_prevenir,
                        **par.get(a.id, {})} for a in c.apprenants],
        "supports": [_support_out(x, f"/api/classes/{c.ref}/supports/{x.id}") for x in _supports(db, c)],
        "indicateurs": {"apprenants": len(c.apprenants), "comptes": sum(1 for a in c.apprenants if a.user_id),
                        "externes": sum(1 for a in c.apprenants if not a.user_id), "seances": len(seances),
                        "terminees": sum(1 for r in seances if seance_terminee(r)), "assiduite": moyenne,
                        "rediffusions": len(recs)},
        "prochaine": (lambda p: seance_out(db, p, formateur=True) if p else None)(_prochaine(db, c)),
        "conservation_jours": s.recordings.conservation_jours,
    }


def classe_apprenant(db: Session, c: Classe, a: ClasseApprenant, *, externe: bool) -> dict:
    """Vue d'un apprenant : prochaine session, rediffusions, assiduité, supports."""
    par, _ = _assiduite(db, c)
    base = f"/api/acces-classe/{a.token}" if externe else f"/api/classes/{c.ref}"
    seances = []
    miennes = [r for r in seances_actives(c) if AF.statut(a, r)]
    faites = {r.id: emargement(db, r) for r in miennes if seance_terminee(r) and AF.suit(a, r)}
    for r in miennes:
        so = seance_out(db, r, formateur=False)
        so["attente"] = AF.statut(a, r) == AF.ATTENTE  # sur liste d'attente : visible, pas rejoignable
        if so["rediffusion"] and so["rediffusion"]["etat"] == "disponible":
            rid = so["rediffusion"]["id"]
            so["rediffusion"]["lien"] = (f"{base}/rediffusions/{rid}" if externe else f"/api/recordings/{rid}/download")
        e = faites.get(r.id)
        so["ma_presence"] = next((x["statut"] for x in e["lignes"] if x["apprenant_id"] == a.id), None) if e else None
        seances.append(so)
    p = _prochaine(db, c, a)
    return {"id": c.ref, "nom": c.nom, "description": c.description, "role": "apprenant", "externe": externe,
            "formateur": c.owner.nom, "moi": {"nom": a.nom or a.email, "email": a.email},
            "seances": seances, "prochaine": next((x for x in seances if p and x["id"] == p.ref), None),
            "assiduite": par.get(a.id), "supports": [_support_out(x, f"{base}/supports/{x.id}") for x in _supports(db, c)],
            "enregistrement_auto": c.enregistrement_auto, "conservation_jours": get_settings().recordings.conservation_jours}


# Création et modification ------------------------------------------------------------

def _max_participants(db: Session, c: Classe) -> int:
    rt = get_runtime(db)
    besoin = len(c.apprenants) + 1 + len(c.formateurs) + 2
    if c.affectation:
        # avec l'affectation, seule compte la session la plus chargée (places ou apprenants affectés)
        plus = max([r.places or AF.occupees(db, r) for r in seances_actives(c)] or [0])
        besoin = min(len(c.apprenants), plus) + 1 + len(c.formateurs) + 2
        if besoin - 2 > rt["max_participants_par_salon"]:
            raise HTTPException(400, f"Au plus {rt['max_participants_par_salon']} participants par session "
                                     "(Administration > Paramètres).")
        return min(rt["max_participants_par_salon"], max(2, besoin))
    if len(c.apprenants) + 1 + len(c.formateurs) > rt["max_participants_par_salon"]:
        raise HTTPException(400, f"Au plus {rt['max_participants_par_salon']} participants par session "
                                 "(Administration > Paramètres).")
    return min(rt["max_participants_par_salon"], max(2, besoin))


def _sync_rooms(db: Session, c: Classe) -> None:
    """Répercute les réglages de la classe sur ses sessions à venir."""
    mp = _max_participants(db, c)
    for r in c.seances:
        if r.annule or r.meetings:
            continue
        r.nom, r.max_participants = c.nom, mp
        r.enregistrement_auto, r.arriere_plan = c.enregistrement_auto, c.arriere_plan


def _add_seance(db: Session, c: Classe, data: SeanceIn) -> Room:
    rt = get_runtime(db)
    if data.duree_min > rt["duree_max_heures"] * 60:
        raise HTTPException(400, f"Durée maximale : {rt['duree_max_heures']} heures.")
    debut = parse_dt(data.debut)
    if not debut:
        raise HTTPException(400, "Indiquez la date et l'heure de chaque session.")
    r = Room(nom=c.nom, description=data.titre.strip(), type="programme", debut=debut, duree_min=data.duree_min,
             owner_id=c.owner_id, salle_attente=False, micros_coupes=True, partage_ecran_tous=False,
             enregistrement_auto=c.enregistrement_auto, max_participants=_max_participants(db, c),
             mode_cours=True, arriere_plan=c.arriere_plan,
             groupe_id=_groupe(c, data.groupe_id), places=data.places)
    r.owner = c.owner
    r.classe = c
    db.add(r)
    return r


def _set_formateurs(db: Session, c: Classe, ids: list[int]) -> None:
    wanted = []
    for uid in dict.fromkeys(ids):
        u = db.get(User, uid)
        if not u or not u.actif or u.role not in ("organisateur", "formateur", "admin"):
            raise HTTPException(400, "Un co-formateur doit être un compte actif formateur ou administrateur.")
        if uid != c.owner_id:
            wanted.append(uid)
    c.formateurs = [f for f in c.formateurs if f.user_id in wanted]
    have = {f.user_id for f in c.formateurs}
    for uid in wanted:
        if uid not in have:
            c.formateurs.append(ClasseFormateur(user_id=uid))


def _groupe(c: Classe, groupe_id: int | None) -> int | None:
    if groupe_id is None:
        return None
    if not any(g.id == groupe_id for g in c.groupes):
        raise HTTPException(400, "Groupe inconnu dans cette classe.")
    return groupe_id


def _add_apprenants(db: Session, c: Classe, items: list[ApprenantIn]) -> list[ClasseApprenant]:
    existing = {(a.email or "").lower() for a in c.apprenants}
    added = []
    for it in items:
        email = it.email.lower()
        if email in existing:
            continue
        u = db.scalar(select(User).where(User.email == email, User.actif.is_(True)))
        a = ClasseApprenant(email=email, nom=(it.nom.strip() or (u.nom if u else "")), user_id=u.id if u else None,
                            organisation=it.organisation.strip(), groupe_id=_groupe(c, it.groupe_id))
        c.apprenants.append(a)
        existing.add(email)
        added.append(a)
    if added:
        AF.recalculer(db, c, added)
        for a in added:
            a.a_prevenir = False  # l'e-mail d'inscription donne déjà leurs sessions
    return added


@router.get("/classes")
def my_classes(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """« Mes classes » : celles que j'anime et celles où je suis inscrit (un administrateur voit toutes les classes)."""
    rows = db.scalars(select(Classe).where(Classe.archivee.is_(False)).order_by(Classe.created_at.desc())).all()
    out = [classe_resume(db, c, user) for c in rows if is_trainer(user, c) or learner_of(user, c)]
    return {"peut_creer": user.role in ("organisateur", "formateur", "admin"), "classes": out}


@router.post("/classes", status_code=201)
def create_classe(data: ClasseIn, tasks: BackgroundTasks, user: User = Depends(require_trainer),
                  db: Session = Depends(get_db)):
    c = Classe(nom=data.nom.strip(), description=data.description.strip(), owner_id=user.id,
               seuil_presence=data.seuil_presence, enregistrement_auto=data.enregistrement_auto,
               arriere_plan=arriere_plans.valider(db, data.arriere_plan))
    c.owner = user
    db.add(c)
    _set_formateurs(db, c, data.formateurs)
    added = _add_apprenants(db, c, data.apprenants)
    _max_participants(db, c)  # refuse une classe plus grande que la limite par session
    for s in data.seances:
        _add_seance(db, c, s)
    log_event(db, "classe", f"{user.nom} a créé la classe « {c.nom} »")
    db.commit()
    if added:
        tasks.add_task(notify_classe, c.id, [a.id for a in added])
    return classe_formateur(db, c, user)


@router.get("/classes/{classe_id}")
def get_classe(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # ancien lien /classes/<numéro> (e-mails déjà envoyés) : accepté pour un formateur ou un inscrit de la classe,
    # qui reçoit la classe avec sa référence (l'interface remplace alors l'adresse) ; sinon 404 comme avant.
    if classe_id.isdigit() and len(classe_id) < 10:
        ancienne = db.get(Classe, int(classe_id))
        if ancienne and not ancienne.archivee and (is_trainer(user, ancienne) or learner_of(user, ancienne)):
            classe_id = ancienne.ref
    c = load_classe(db, classe_id)
    if is_trainer(user, c):
        return classe_formateur(db, c, user)
    a = learner_of(user, c)
    if not a:
        raise HTTPException(404, "Classe introuvable.")
    if a.user_id is None:
        a.user_id = user.id  # inscrit par son adresse avant d'avoir un compte
        db.commit()
    return classe_apprenant(db, c, a, externe=False)


@router.patch("/classes/{classe_id}")
def update_classe(classe_id: str, data: ClassePatch, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    for f in ("nom", "description", "seuil_presence", "enregistrement_auto"):
        v = getattr(data, f)
        if v is not None:
            setattr(c, f, v.strip() if isinstance(v, str) else v)
    if data.arriere_plan is not None:
        c.arriere_plan = arriere_plans.valider(db, data.arriere_plan)
    if data.formateurs is not None:
        _set_formateurs(db, c, data.formateurs)
    if data.affectation:
        AF.activer(db, c)
    elif data.affectation is False and c.affectation:
        raise HTTPException(400, "L'affectation par session ne se désactive pas : affectez tous les apprenants "
                                 "à toutes les sessions pour revenir au fonctionnement d'avant.")
    _sync_rooms(db, c)
    db.commit()
    return classe_formateur(db, c, user)


@router.delete("/classes/{classe_id}")
async def archive_classe(classe_id: str, tasks: BackgroundTasks, user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    """Archive la classe : les sessions à venir sont annulées (les apprenants sont prévenus)."""
    c = trainer_classe(db, classe_id, user)
    if any(active_meeting(db, r) for r in c.seances):
        raise HTTPException(409, "Une session est en cours : terminez-la avant d'archiver la classe.")
    annulees = []
    for r in c.seances:
        if not r.annule and not r.meetings:
            r.annule = True
            if r.debut and r.debut > utcnow():
                annulees.append(r.id)
    c.archivee = True
    log_event(db, "classe", f"{user.nom} a archivé la classe « {c.nom} »")
    db.commit()
    for rid in annulees:
        tasks.add_task(notify_room, rid, "annulation")
    return {"ok": True}


@router.delete("/classes/{classe_id}/definitivement")
async def delete_classe(classe_id: str, tasks: BackgroundTasks, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    """Supprime définitivement la classe : créateur ou administrateur. Elle disparaît aussitôt (archivée, sessions
    annulées, liens personnels désactivés) ; ensuite, en tâche de fond, les apprenants des sessions à venir sont
    prévenus, puis la classe et tout ce qui s'y rattache est effacé : sessions, réunions, présences, émargement,
    apprenants, supports, enregistrements et fichiers partagés (fichiers compris)."""
    c = trainer_classe(db, classe_id, user)
    if not peut_supprimer(user, c):
        raise HTTPException(403, "Seul le créateur de la classe ou un administrateur la supprime. Vous pouvez l'archiver.")
    if any(active_meeting(db, r) for r in c.seances):
        raise HTTPException(409, "Une session est en cours : terminez-la avant de supprimer la classe.")
    annulees = [r.id for r in c.seances if not r.annule and not r.meetings and r.debut and r.debut > utcnow()]
    for r in c.seances:
        r.annule = True
    c.archivee = True
    log_event(db, "classe", f"{user.nom} a supprimé la classe « {c.nom} »")
    db.commit()
    tasks.add_task(_annoncer_puis_effacer, c.id, annulees)
    return {"ok": True}


def _annoncer_puis_effacer(classe_id: int, annulees: list[int]) -> None:
    for rid in annulees:
        try:
            notify_room(rid, "annulation")
        except Exception:  # noqa: BLE001 — une annonce en échec n'empêche pas la suppression
            log.exception("Annonce d'annulation de la session %s", rid)
    effacer_classe(classe_id)


def effacer_classe(classe_id: int) -> None:
    """Efface la classe et tout ce qui s'y rattache, fichiers compris (voir delete_classe)."""
    db = SessionLocal()
    try:
        c = db.get(Classe, classe_id)
        if not c:
            return
        # supports d'abord : ils peuvent viser une session
        for sup in db.scalars(select(ClasseSupport).where(ClasseSupport.classe_id == c.id)).all():
            (supports_dir() / sup.id).unlink(missing_ok=True)
            db.delete(sup)
        db.flush()
        for r in list(c.seances):
            effacer_seance(db, r)
        db.flush()
        db.delete(c)              # formateurs et apprenants : en cascade
        db.commit()
        log.info("Classe %s supprimée définitivement", classe_id)
    except Exception:
        db.rollback()
        log.exception("Suppression définitive de la classe %s", classe_id)
        raise
    finally:
        db.close()


# Sessions -----------------------------------------------------------------------------

@router.post("/classes/{classe_id}/seances", status_code=201)
def add_seances(classe_id: str, data: list[SeanceIn], user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    if not data:
        raise HTTPException(400, "Aucune session à ajouter.")
    nouvelles = [_add_seance(db, c, s) for s in data]
    AF.recalculer(db, c, sessions=nouvelles)
    for a in c.apprenants:
        if any(AF.statut(a, r) for r in nouvelles):
            a.a_prevenir = True
    db.commit()
    return classe_formateur(db, c, user)


@router.patch("/classes/{classe_id}/seances/{room_id}")
def update_seance(classe_id: str, room_id: str, data: SeancePatch, tasks: BackgroundTasks,
                  user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    r = _seance(db, c, room_id)
    if r.meetings:
        raise HTTPException(409, "Cette session a déjà eu lieu.")
    before = (r.debut, r.duree_min)
    if data.titre is not None:
        r.description = data.titre.strip()
    if data.duree_min is not None:
        if data.duree_min > get_runtime(db)["duree_max_heures"] * 60:
            raise HTTPException(400, "Durée trop longue.")
        r.duree_min = data.duree_min
    if data.debut is not None:
        r.debut = parse_dt(data.debut)
        r.rappel_envoye = False
    regroupe = False
    if data.groupe_tous or data.groupe_id is not None:
        nouveau = None if data.groupe_tous else _groupe(c, data.groupe_id)
        regroupe, r.groupe_id = nouveau != r.groupe_id, nouveau
    if regroupe:
        AF.recalculer(db, c, sessions=[r])
    if data.places is not None:
        r.places = data.places or None
        AF.ajuster_places(db, r)
    _sync_rooms(db, c)
    db.commit()
    if before != (r.debut, r.duree_min):
        tasks.add_task(notify_room, r.id, "modification")
    return classe_formateur(db, c, user)


@router.delete("/classes/{classe_id}/seances/{room_id}")
def cancel_seance(classe_id: str, room_id: str, tasks: BackgroundTasks, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    r = _seance(db, c, room_id)
    if r.meetings:
        raise HTTPException(409, "Cette session a déjà eu lieu : elle reste dans l'historique.")
    r.annule = True
    db.commit()
    if r.debut and r.debut > utcnow():
        tasks.add_task(notify_room, r.id, "annulation")
    return classe_formateur(db, c, user)


# Apprenants --------------------------------------------------------------------------

@router.post("/classes/{classe_id}/apprenants", status_code=201)
def add_apprenants(classe_id: str, data: list[ApprenantIn], tasks: BackgroundTasks,
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    added = _add_apprenants(db, c, data)
    _sync_rooms(db, c)
    if added:
        log_event(db, "classe", f"{len(added)} apprenant(s) inscrit(s) à « {c.nom} »")
    db.commit()
    if added:
        tasks.add_task(notify_classe, c.id, [a.id for a in added])
    return classe_formateur(db, c, user)


@router.delete("/classes/{classe_id}/apprenants/{apprenant_id}")
def remove_apprenant(classe_id: str, apprenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Retire l'apprenant : son lien personnel cesse aussitôt de fonctionner."""
    c = trainer_classe(db, classe_id, user)
    a = next((x for x in c.apprenants if x.id == apprenant_id), None)
    if not a:
        raise HTTPException(404, "Apprenant introuvable.")
    for corr in db.scalars(select(PresenceCorrection).where(PresenceCorrection.apprenant_id == a.id)):
        db.delete(corr)
    liberees = [r for r in seances_actives(c) if AF.statut(a, r) == AF.AFFECTE] if c.affectation else []
    c.apprenants.remove(a)
    db.flush()
    for r in liberees:
        AF.promouvoir(db, r)  # sa place revient au premier de la liste d'attente
    db.commit()
    return classe_formateur(db, c, user)


@router.patch("/classes/{classe_id}/apprenants/{apprenant_id}")
def update_apprenant(classe_id: str, apprenant_id: int, data: ApprenantPatch, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """Nom, organisation et groupe d'un apprenant (changer de groupe recalcule ses sessions « groupe »)."""
    c = trainer_classe(db, classe_id, user)
    a = next((x for x in c.apprenants if x.id == apprenant_id), None)
    if not a:
        raise HTTPException(404, "Apprenant introuvable.")
    if data.nom is not None:
        a.nom = data.nom.strip()
    if data.organisation is not None:
        a.organisation = data.organisation.strip()
    if data.sans_groupe or data.groupe_id is not None:
        nouveau = None if data.sans_groupe else _groupe(c, data.groupe_id)
        if nouveau != a.groupe_id:
            a.groupe_id = nouveau
            AF.recalculer(db, c, [a])
    db.commit()
    return AF.grille(db, c)


@router.post("/classes/{classe_id}/apprenants/envoyer")
def envoyer_apprenants(classe_id: str, data: EnvoiApprenantsIn, user: User = Depends(current_user),
                       db: Session = Depends(get_db)):
    """E-mail aux apprenants choisis, tout de suite ou à une date précise (envoi programmé, annulable).
    Un envoi programmé est recalculé au départ : il donne les sessions et liens à jour."""
    from datetime import timedelta

    from ..notify import MODELES, lot_apprenants
    c = trainer_classe(db, classe_id, user)
    if data.modele not in MODELES:
        raise HTTPException(400, "Modèle d'e-mail attendu : inscription ou sessions.")
    choisis = [a for a in c.apprenants if a.id in set(data.apprenant_ids)]
    if len(choisis) != len(set(data.apprenant_ids)):
        raise HTTPException(404, "Apprenant introuvable dans cette classe.")
    quand = parse_dt(data.quand) if data.quand else None
    if quand is not None:
        now = utcnow()
        if quand < now + timedelta(minutes=1):
            raise HTTPException(400, "Choisissez une date et une heure à venir (ou « Maintenant »).")
        if quand > now + timedelta(days=180):
            raise HTTPException(400, "Un envoi se programme au plus 180 jours à l'avance.")
    lot = lot_apprenants(db, c, choisis, data.modele, par=user.id, planifie_at=quand)
    log_event(db, "classe", f"{user.nom} a {'programmé' if quand else 'envoyé'} {len(lot.messages)} e-mail(s) "
                            f"« {MODELES[data.modele]} » pour « {c.nom} »")
    db.commit()
    return {"lot": lot.id, "total": len(lot.messages), "planifie_le": iso(lot.planifie_at)}


# Groupes et affectation aux sessions --------------------------------------------------

@router.post("/classes/{classe_id}/groupes", status_code=201)
def add_groupe(classe_id: str, data: GroupeIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    nom = data.nom.strip()
    if any(g.nom.lower() == nom.lower() for g in c.groupes):
        raise HTTPException(409, f"Le groupe « {nom} » existe déjà.")
    c.groupes.append(ClasseGroupe(nom=nom, libelle=data.libelle.strip()))
    db.commit()
    return AF.grille(db, c)


@router.patch("/classes/{classe_id}/groupes/{groupe_id}")
def update_groupe(classe_id: str, groupe_id: int, data: GroupeIn, user: User = Depends(current_user),
                  db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    g = next((x for x in c.groupes if x.id == groupe_id), None)
    if not g:
        raise HTTPException(404, "Groupe introuvable.")
    nom = data.nom.strip()
    if any(x.id != g.id and x.nom.lower() == nom.lower() for x in c.groupes):
        raise HTTPException(409, f"Le groupe « {nom} » existe déjà.")
    g.nom, g.libelle = nom, data.libelle.strip()
    db.commit()
    return AF.grille(db, c)


@router.delete("/classes/{classe_id}/groupes/{groupe_id}")
def delete_groupe(classe_id: str, groupe_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Supprime le groupe : ses apprenants restent inscrits, sans groupe ; ses sessions s'ouvrent à tous."""
    c = trainer_classe(db, classe_id, user)
    g = next((x for x in c.groupes if x.id == groupe_id), None)
    if not g:
        raise HTTPException(404, "Groupe introuvable.")
    touches = [r for r in seances_actives(c) if r.groupe_id == g.id]
    for a in c.apprenants:
        if a.groupe_id == g.id:
            a.groupe_id = None
    for r in c.seances:
        if r.groupe_id == g.id:
            r.groupe_id = None
    c.groupes.remove(g)
    AF.recalculer(db, c)
    for r in touches:
        AF.ajuster_places(db, r)
    db.commit()
    return AF.grille(db, c)


@router.get("/classes/{classe_id}/affectations")
def get_affectations(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Grille apprenants × sessions : affecté, en attente ou non concerné, avec les places de chaque session."""
    c = trainer_classe(db, classe_id, user)
    return AF.grille(db, c)


@router.put("/classes/{classe_id}/affectations")
def set_affectations(classe_id: str, data: AffectationsIn, user: User = Depends(current_user),
                     db: Session = Depends(get_db)):
    """Applique des changements de la grille (ou de la vue par session). Active l'affectation si besoin."""
    c = trainer_classe(db, classe_id, user)
    AF.activer(db, c)
    apprenants = {a.id: a for a in c.apprenants}
    sessions = {r.ref: r for r in seances_actives(c)}
    resultat = []
    for ch in data.changements:
        a, r = apprenants.get(ch.apprenant_id), sessions.get(ch.room_id)
        if not a or not r:
            raise HTTPException(404, "Apprenant ou session introuvable dans cette classe.")
        if seance_terminee(r) or active_meeting(db, r):
            raise HTTPException(409, f"La session {seance_numero(r)} a déjà eu lieu ou est en cours : "
                                     "son affectation ne change plus.")
        if ch.affecte:
            resultat.append({"apprenant_id": a.id, "room_id": r.ref, "statut": AF.affecter(db, a, r)})
        else:
            AF.retirer(db, a, r)
            resultat.append({"apprenant_id": a.id, "room_id": r.ref, "statut": None})
    _sync_rooms(db, c)
    db.commit()
    return {**AF.grille(db, c), "resultat": resultat}


@router.post("/classes/{classe_id}/affectations/prevenir")
def prevenir(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """« Enregistrer et prévenir » : un e-mail à chaque apprenant dont les sessions ont changé,
    par la file d'envoi. Renvoie le lot pour suivre la progression."""
    from .. import mailer
    from ..mailqueue import Courrier, LotEnCours, envoyer_lot
    c = trainer_classe(db, classe_id, user)
    cibles = [a for a in c.apprenants if a.a_prevenir]
    if not cibles:
        raise HTTPException(400, "Aucun apprenant à prévenir : les affectations n'ont pas changé.")
    courriers = []
    for a in cibles:
        m = mailer.build_affectation_email(c, a)
        if m:
            courriers.append(Courrier(a.email, a.nom, m))
        a.a_prevenir = False
    try:
        lot = envoyer_lot(db, f"Affectation aux sessions · {c.nom}", courriers, classe_id=c.id, par=user.id,
                          exclusif=True)
    except LotEnCours:
        raise HTTPException(409, "Un envoi des affectations est déjà en cours pour cette classe : "
                                 "attendez sa fin ou annulez-le.") from None
    log_event(db, "classe", f"{user.nom} a prévenu {len(courriers)} apprenant(s) de « {c.nom} » de leurs sessions")
    db.commit()
    return {"lot": lot.id, "total": len(courriers)}


@router.post("/classes/{classe_id}/apprenants/{apprenant_id}/renvoyer")
def resend_link(classe_id: str, apprenant_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    a = next((x for x in c.apprenants if x.id == apprenant_id), None)
    if not a:
        raise HTTPException(404, "Apprenant introuvable.")
    lot = notify_classe(c.id, [a.id], par=user.id)
    if lot is None:
        raise HTTPException(500, "L'e-mail n'a pas pu être préparé : consultez le journal de l'API (meet.mail).")
    return {"ok": True, "lot": lot}


# Import Excel / CSV et export ----------------------------------------------------------

@router.post("/classes/{classe_id}/import/analyse")
async def import_analyse(classe_id: str, fichier: UploadFile, correspondance: str = Form(default=""),
                         creer_groupes: bool = Form(default=True), user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    """Lit le fichier, reconnaît les colonnes (ou applique « correspondance », JSON champ -> colonne)
    et vérifie chaque ligne. Rien n'est enregistré : la validation reçoit les lignes renvoyées ici."""
    import json

    from .. import import_apprenants as IMP
    c = trainer_classe(db, classe_id, user)
    contenu = await fichier.read(IMP.MAX_OCTETS + 1)
    try:
        entetes, lignes = IMP.lire(fichier.filename or "", contenu)
    except IMP.ImportErreur as e:
        raise HTTPException(400, str(e)) from None
    corr = IMP.deviner(entetes)
    if correspondance:
        try:
            choisi = json.loads(correspondance)
            corr = {k: (int(choisi[k]) if choisi.get(k) not in (None, "") else None) if k in choisi else corr[k]
                    for k in IMP.CHAMPS}
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(400, "Correspondance des colonnes illisible.") from None
    if corr["email"] is None:
        raise HTTPException(400, "Aucune colonne d'adresse e-mail reconnue : choisissez-la dans la correspondance.")
    rows = IMP.extraire(entetes, lignes, corr)
    return {"fichier": fichier.filename, "entetes": entetes, "apercu": lignes[:5], "correspondance": corr,
            "champs": [{"cle": k, "libelle": IMP.LIBELLES[k]} for k in IMP.CHAMPS],
            **IMP.verifier(db, c, rows, creer_groupes=creer_groupes)}


@router.post("/classes/{classe_id}/import/verifier")
def import_verifier(classe_id: str, data: ImportIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Vérifie à nouveau les lignes (après une correction dans l'interface)."""
    from .. import import_apprenants as IMP
    c = trainer_classe(db, classe_id, user)
    return IMP.verifier(db, c, [x.model_dump() for x in data.lignes], creer_groupes=data.creer_groupes)


@router.post("/classes/{classe_id}/import/valider")
def import_valider(classe_id: str, data: ImportIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Inscrit les apprenants valides, crée les groupes, applique les sessions ; les lignes en erreur sont ignorées.
    Les e-mails partent par la file d'envoi (lots renvoyés pour suivre la progression)."""
    from .. import import_apprenants as IMP
    from .. import mailer
    from ..mailqueue import Courrier, envoyer_lot
    c = trainer_classe(db, classe_id, user)
    v = IMP.verifier(db, c, [x.model_dump() for x in data.lignes], creer_groupes=data.creer_groupes)
    valides = [x for x in v["lignes"] if x["statut"] != "erreur"]
    if not valides:
        raise HTTPException(400, "Aucune ligne valide à importer.")
    AF.activer(db, c)
    groupes = {IMP._norm(g.nom): g for g in c.groupes}
    for nom in v["resume"]["nouveaux_groupes"]:
        if IMP._norm(nom) not in groupes:
            g = ClasseGroupe(nom=nom)
            c.groupes.append(g)
            groupes[IMP._norm(nom)] = g
    db.flush()
    par_numero = {seance_numero(r): r for r in seances_actives(c) if not r.meetings}
    inscrits = AF.par_email(db, c)
    nouveaux, modifies = [], []
    for x in valides:
        g = groupes.get(IMP._norm(x["groupe"])) if x["groupe"] else None
        a = inscrits.get(x["email"])
        if a is None:
            u = db.scalar(select(User).where(User.email == x["email"], User.actif.is_(True)))
            a = ClasseApprenant(email=x["email"], nom=x["nom"] or (u.nom if u else ""), user_id=u.id if u else None,
                                organisation=x["organisation"], groupe_id=g.id if g else None)
            c.apprenants.append(a)
            inscrits[x["email"]] = a
            nouveaux.append(a)
        else:
            a.nom = x["nom"] or a.nom
            a.organisation = x["organisation"] or a.organisation
            if x["groupe"]:
                a.groupe_id = g.id if g else None
            modifies.append(a)
        db.flush()
        if x["numeros"] is not None:
            AF.appliquer_liste(db, a, [par_numero[n] for n in x["numeros"] if n in par_numero])
        else:
            AF.recalculer(db, c, [a])
    _sync_rooms(db, c)
    lots = []
    if data.prevenir:
        if nouveaux:
            courriers = [Courrier(a.email, a.nom, m, cible=f"apprenant:{a.id}") for a in nouveaux
                         if (m := mailer.preparer_inscription(c, a))]
            lots.append(envoyer_lot(db, f"Inscriptions · {c.nom}", courriers, classe_id=c.id, par=user.id))
        changes = [a for a in modifies if a.a_prevenir]
        if changes:
            courriers = [Courrier(a.email, a.nom, m) for a in changes if (m := mailer.build_affectation_email(c, a))]
            lots.append(envoyer_lot(db, f"Affectation aux sessions · {c.nom}", courriers, classe_id=c.id, par=user.id))
    # nouveaux : l'e-mail d'inscription donne leurs sessions ; sans « prévenir », les déjà inscrits restent à prévenir
    for a in nouveaux + (modifies if data.prevenir else []):
        a.a_prevenir = False
    log_event(db, "classe", f"{user.nom} a importé {len(nouveaux)} apprenant(s) dans « {c.nom} » "
                            f"({len(modifies)} mis à jour)")
    db.commit()
    return {"nouveaux": len(nouveaux), "mis_a_jour": len(modifies), "ignores": len(v["lignes"]) - len(valides),
            "lots": [x.id for x in lots], "grille": AF.grille(db, c)}


@router.get("/classes/{classe_id}/import/modele.xlsx")
def import_modele(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Modèle Excel à remplir : mode d'emploi, apprenants (une ligne d'exemple), sessions de la classe."""
    from ..export_excel import modele
    c = trainer_classe(db, classe_id, user)
    return _xlsx(modele(c), f"modele-apprenants-{c.nom}")


@router.get("/classes/{classe_id}/affectations.xlsx")
def export_affectations(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Affectations de la classe : une ligne par apprenant, une colonne par session."""
    from ..export_excel import affectations
    c = trainer_classe(db, classe_id, user)
    return _xlsx(affectations(db, c), f"affectations-{c.nom}")


def _xlsx(contenu: bytes, nom: str) -> StreamingResponse:
    nom = re.sub(r"[^\w-]+", "-", nom).strip("-")[:80] or "classe"
    return StreamingResponse(iter([contenu]),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{nom}.xlsx"'})


# Émargement --------------------------------------------------------------------------

@router.get("/classes/{classe_id}/seances/{room_id}/emargement")
def get_emargement(classe_id: str, room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    return {"classe": c.nom, **emargement(db, _seance(db, c, room_id))}


@router.put("/classes/{classe_id}/seances/{room_id}/emargement/{apprenant_id}")
def correct_emargement(classe_id: str, room_id: str, apprenant_id: int, data: CorrectionIn,
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    r = _seance(db, c, room_id)
    if not any(a.id == apprenant_id for a in c.apprenants):
        raise HTTPException(404, "Apprenant introuvable.")
    corr = db.scalar(select(PresenceCorrection).where(PresenceCorrection.room_id == r.id,
                                                      PresenceCorrection.apprenant_id == apprenant_id))
    if data.statut is None:
        if corr:
            db.delete(corr)
    elif data.statut not in STATUTS:
        raise HTTPException(400, "Statut attendu : present, partiel ou absent.")
    elif corr:
        corr.statut, corr.par, corr.at = data.statut, user.id, utcnow()
    else:
        db.add(PresenceCorrection(room_id=r.id, apprenant_id=apprenant_id, statut=data.statut, par=user.id))
    db.commit()
    return {"classe": c.nom, **emargement(db, r)}


@router.get("/classes/{classe_id}/seances/{room_id}/emargement.csv")
def emargement_csv(classe_id: str, room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    e = emargement(db, _seance(db, c, room_id))
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Classe", "Session", "Date", "Apprenant", "E-mail", "Accès", "Durée (min)", "Part de la session (%)",
                "Statut", "Corrigé"])
    libelle = {"present": "Présent", "partiel": "Partiel", "absent": "Absent"}
    for ligne in e["lignes"]:
        w.writerow([c.nom, f"{e['numero']} {e['titre']}".strip(), (e["debut"] or "")[:10], ligne["nom"], ligne["email"],
                    "Compte Meet" if ligne["compte"] else "Externe", ligne["duree_min"], ligne["pourcentage"],
                    libelle[ligne["statut"]], "oui" if ligne["corrige"] else ""])
    nom = re.sub(r"[^\w-]+", "-", f"emargement-{c.nom}-seance-{e['numero']}").strip("-")
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{nom}.csv"'})


@router.get("/classes/{classe_id}/seances/{room_id}/presence-direct")
async def live_presence(classe_id: str, room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Pendant la session : apprenants connectés et absents à cet instant."""
    c = trainer_classe(db, classe_id, user)
    r = _seance(db, c, room_id)
    connectes = {p["identity"] for p in await get_livekit().list_participants(r)} if active_meeting(db, r) else set()
    rows = [{"apprenant_id": a.id, "nom": a.nom or a.email, "externe": a.user_id is None,
             "connecte": bool(_identities(db, a) & connectes)} for a in AF.apprenants_de(r)]
    return {"total": len(rows), "connectes": sum(1 for x in rows if x["connecte"]), "apprenants": rows,
            "seuil": c.seuil_presence}


# Supports ----------------------------------------------------------------------------

def supports_dir() -> Path:
    d = Path(get_settings().data_dir) / "supports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _safe_name(name: str) -> str:
    name = Path(name or "fichier").name
    name = re.sub(r"[\x00-\x1f\\/:*?\"<>|]+", "_", name).strip(" .")
    return (name or "fichier")[:180]


@router.post("/classes/{classe_id}/supports", status_code=201)
async def upload_support(classe_id: str, fichier: UploadFile, seance_id: str | None = Form(default=None),
                         user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    seance = _seance(db, c, seance_id) if seance_id else None
    sup = ClasseSupport(classe_id=c.id, room_id=seance.id if seance else None, nom=_safe_name(fichier.filename),
                        type=(fichier.content_type or "application/octet-stream")[:120], auteur=user.nom)
    db.add(sup)
    db.flush()
    path = supports_dir() / sup.id
    size = 0
    with path.open("wb") as out:
        while chunk := await fichier.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_SUPPORT:
                out.close()
                path.unlink(missing_ok=True)
                raise HTTPException(413, "Fichier trop lourd : 50 Mo au plus.")
            out.write(chunk)
    sup.taille = size
    db.commit()
    return _support_out(sup, f"/api/classes/{c.ref}/supports/{sup.id}")


def _send_support(sup: ClasseSupport) -> FileResponse:
    path = supports_dir() / sup.id
    if not path.is_file():
        raise HTTPException(404, "Le fichier n'est plus sur le serveur.")
    return FileResponse(path, media_type=sup.type, filename=sup.nom)


@router.get("/classes/{classe_id}/supports/{support_id}")
def download_support(classe_id: str, support_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = load_classe(db, classe_id)
    if not (is_trainer(user, c) or learner_of(user, c)):
        raise HTTPException(404, "Classe introuvable.")
    sup = db.get(ClasseSupport, support_id)
    if not sup or sup.classe_id != c.id:
        raise HTTPException(404, "Support introuvable.")
    return _send_support(sup)


@router.delete("/classes/{classe_id}/supports/{support_id}")
def delete_support(classe_id: str, support_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = trainer_classe(db, classe_id, user)
    sup = db.get(ClasseSupport, support_id)
    if not sup or sup.classe_id != c.id:
        raise HTTPException(404, "Support introuvable.")
    (supports_dir() / sup.id).unlink(missing_ok=True)
    db.delete(sup)
    db.commit()
    return {"ok": True}


# Lien personnel d'un apprenant externe --------------------------------------------------

@router.get("/acces-classe/{token}")
def external_view(token: str, db: Session = Depends(get_db)):
    a = by_token(db, token)
    return classe_apprenant(db, a.classe, a, externe=True)


MAX_ESSAIS_CODE = 8
_essais_code: dict[str, int] = {}  # codes erronés par lien personnel (mémoire du processus)


def _entree(db: Session, a: ClasseApprenant, r: Room) -> dict:
    return {"statut": "admis", "token": make_token(r, a.identity, a.nom or a.email, admin=False),
            "url": get_settings().ws_url, "salon": room_out(db, r), "externe": True}


@router.post("/acces-classe/{token}/seances/{room_id}/rejoindre")
def external_join(token: str, room_id: str, data: RejoindreIn | None = None, db: Session = Depends(get_db)):
    """Session démarrée, par le lien personnel : avec le code d'accès de la session, entrée aussitôt ;
    sans code, demande d'accès en salle d'attente (un formateur admet), suivie par /demande/{ticket}."""
    from ..db import WaitingEntry
    a = by_token(db, token)
    r = _seance(db, a.classe, room_id)
    if not AF.suit(a, r):
        raise HTTPException(403, "Vous n'êtes pas affecté(e) à cette session"
                                 + (" : vous êtes sur liste d'attente." if AF.statut(a, r) == AF.ATTENTE else "."))
    m = active_meeting(db, r)
    if not m:
        raise HTTPException(409, "La session n'a pas encore commencé : le formateur doit la démarrer.")
    code = (data.code if data else "").strip().replace(" ", "")
    if code:
        if _essais_code.get(token, 0) >= MAX_ESSAIS_CODE:
            raise HTTPException(429, "Trop de codes erronés : demandez l'accès au formateur.")
        if not hmac.compare_digest(code, r.code_acces):
            _essais_code[token] = _essais_code.get(token, 0) + 1
            raise HTTPException(403, "Code d'accès incorrect. Il figure dans vos e-mails de la session ; "
                                     "sinon, demandez l'accès au formateur.")
        _essais_code.pop(token, None)
        return _entree(db, a, r)
    w = db.scalar(select(WaitingEntry).where(WaitingEntry.meeting_id == m.id, WaitingEntry.apprenant_id == a.id,
                                             WaitingEntry.statut == "attente"))
    if not w:
        w = WaitingEntry(room_id=r.id, meeting_id=m.id, nom=a.nom or a.email, apprenant_id=a.id)
        db.add(w)
        db.commit()
    return {"statut": "attente", "ticket": w.ticket}


@router.get("/acces-classe/{token}/demande/{ticket}")
def external_demande(token: str, ticket: str, db: Session = Depends(get_db)):
    """Demande d'accès sans code : attente, admis (avec le jeton d'entrée) ou refusée."""
    from ..db import WaitingEntry
    a = by_token(db, token)
    w = db.scalar(select(WaitingEntry).where(WaitingEntry.ticket == ticket))
    if not w or w.apprenant_id != a.id:
        raise HTTPException(404, "Demande introuvable.")
    r = _seance(db, a.classe, w.room_id)
    m = active_meeting(db, r)
    if not m or m.id != w.meeting_id or w.statut == "refuse":
        return {"statut": "refuse", "ticket": w.ticket}
    if w.statut == "admis":
        return {**_entree(db, a, r), "ticket": w.ticket}
    return {"statut": "attente", "ticket": w.ticket}


@router.get("/acces-classe/{token}/supports/{support_id}")
def external_support(token: str, support_id: str, db: Session = Depends(get_db)):
    a = by_token(db, token)
    sup = db.get(ClasseSupport, support_id)
    if not sup or sup.classe_id != a.classe_id:
        raise HTTPException(404, "Support introuvable.")
    return _send_support(sup)


@router.get("/acces-classe/{token}/rediffusions/{rec_id}")
def external_recording(token: str, rec_id: int, db: Session = Depends(get_db)):
    from .recordings import send_recording
    a = by_token(db, token)
    rec = db.get(Recording, rec_id)
    if not rec or not rec.room or rec.room.classe_id != a.classe_id or not AF.suit(a, rec.room):
        raise HTTPException(404, "Enregistrement introuvable.")
    return send_recording(rec)


def purge_supports_orphelins() -> int:
    """Fichiers de supports sans ligne en base (dépôt interrompu)."""
    from ..db import SessionLocal
    db = SessionLocal()
    try:
        known = set(db.scalars(select(ClasseSupport.id)))
    finally:
        db.close()
    n = 0
    for f in supports_dir().iterdir():
        if f.is_file() and f.name not in known and (time.time() - f.stat().st_mtime) > 3600:
            f.unlink(missing_ok=True)
            n += 1
    return n

