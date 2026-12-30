"""Suivi des envois groupés (file d'envoi) : progression, pause, reprise, annulation, relance des échecs."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import mailqueue as Q
from ..db import Classe, EnvoiLot, Room, User, get_db
from ..security import can_manage, current_user, is_trainer

router = APIRouter(prefix="/api", tags=["envois"])


def peut_suivre(db: Session, user: User, lot: EnvoiLot) -> bool:
    """Le créateur du lot, un administrateur, un formateur de la classe ou l'organisateur de la salle de réunion."""
    if user.role == "admin" or lot.cree_par == user.id:
        return True
    if lot.classe_id:
        c = db.get(Classe, lot.classe_id)
        return bool(c and is_trainer(user, c))
    if lot.room_id:
        r = db.get(Room, lot.room_id)
        return bool(r and can_manage(user, r))
    return False


def _lot(db: Session, lot_id: int, user: User) -> EnvoiLot:
    lot = db.get(EnvoiLot, lot_id)
    if not lot or not peut_suivre(db, user, lot):
        raise HTTPException(404, "Envoi introuvable.")
    return lot


@router.get("/envois")
def list_envois(classe_id: str | None = None, room_id: str | None = None, actifs: bool = False,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Derniers envois d'une classe ou d'une salle de réunion (ou les miens) ; actifs : en cours ou en pause."""
    q = select(EnvoiLot).order_by(EnvoiLot.id.desc()).limit(20)
    if classe_id:  # référence publique de la classe
        c = db.scalar(select(Classe).where(Classe.ref == classe_id))
        q = q.where(EnvoiLot.classe_id == (c.id if c else -1))
    elif room_id:  # référence publique de la salle de réunion
        r = db.scalar(select(Room).where(Room.ref == room_id))
        q = q.where(EnvoiLot.room_id == (r.id if r else -1))
    elif user.role != "admin":
        q = q.where(EnvoiLot.cree_par == user.id)
    if actifs:
        q = q.where(EnvoiLot.etat.in_(("planifie", "en_cours", "pause")))
    return [Q.lot_out(x, details=False) for x in db.scalars(q) if peut_suivre(db, user, x)]


@router.get("/envois/{lot_id}")
def get_envoi(lot_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return Q.lot_out(_lot(db, lot_id, user))


@router.post("/envois/{lot_id}/pause")
def pause_envoi(lot_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lot = _lot(db, lot_id, user)
    if lot.etat != "en_cours":
        raise HTTPException(409, "Cet envoi n'est pas en cours.")
    Q.pause(db, lot)
    db.commit()
    db.expire_all()  # la file a pu avancer depuis (envoi immédiat sans Redis)
    return Q.lot_out(lot)


@router.post("/envois/{lot_id}/reprendre")
def reprendre_envoi(lot_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    lot = _lot(db, lot_id, user)
    if lot.etat != "pause":
        raise HTTPException(409, "Cet envoi n'est pas en pause.")
    Q.reprendre_lot(db, lot)
    db.commit()
    db.expire_all()  # la file a pu avancer depuis (envoi immédiat sans Redis)
    return Q.lot_out(lot)


@router.post("/envois/{lot_id}/annuler")
def annuler_envoi(lot_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Annule les e-mails pas encore partis (ceux déjà envoyés le restent), ou un envoi programmé."""
    lot = _lot(db, lot_id, user)
    if lot.etat not in ("en_cours", "pause", "planifie"):
        raise HTTPException(409, "Cet envoi est déjà terminé.")
    Q.annuler(db, lot)
    db.commit()
    db.expire_all()  # la file a pu avancer depuis (envoi immédiat sans Redis)
    return Q.lot_out(lot)


@router.post("/envois/{lot_id}/lancer")
def lancer_envoi(lot_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Envoi programmé : le faire partir tout de suite."""
    lot = _lot(db, lot_id, user)
    if lot.etat != "planifie":
        raise HTTPException(409, "Cet envoi n'est pas programmé.")
    Q.lancer(db, lot)
    db.commit()
    db.expire_all()  # la file a pu avancer depuis (envoi immédiat sans Redis)
    return Q.lot_out(lot)


@router.post("/envois/{lot_id}/relancer")
def relancer_envoi(lot_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Remet en file les e-mails en échec (nouvelle série d'essais)."""
    lot = _lot(db, lot_id, user)
    if not Q.relancer_echecs(db, lot):
        raise HTTPException(400, "Aucun e-mail en échec à relancer.")
    db.commit()
    db.expire_all()  # la file a pu avancer depuis (envoi immédiat sans Redis)
    return Q.lot_out(lot)


# --- Rapport d'envoi d'une classe ---------------------------------------------------------------

def _messages_classe(db: Session, classe_id: int):
    from ..db import EnvoiMessage
    return db.execute(select(EnvoiMessage, EnvoiLot).join(EnvoiLot, EnvoiLot.id == EnvoiMessage.lot_id)
                      .where(EnvoiLot.classe_id == classe_id).order_by(EnvoiMessage.id)).all()


def rapport_classe(db: Session, c: Classe) -> dict:
    """Tous les e-mails de la classe : par envoi groupé et par apprenant (reçus, échecs, dernier e-mail)."""
    from ..common import iso
    lots = db.scalars(select(EnvoiLot).where(EnvoiLot.classe_id == c.id).order_by(EnvoiLot.id.desc())).all()
    rows = _messages_classe(db, c.id)
    compte = {k: sum(1 for m, _ in rows if m.statut == k) for k in ("envoye", "echec", "annule", "file", "cours")}
    programmes = sum(1 for m, lot in rows if lot.etat == "planifie" and m.statut == "file")
    par_email: dict[str, list] = {}
    for m, lot in rows:
        par_email.setdefault(m.destinataire.lower(), []).append((m, lot))
    apprenants = []
    for a in c.apprenants:
        ms = par_email.get((a.email or "").lower(), [])
        recus = [m for m, _ in ms if m.statut == "envoye"]
        dernier = max(recus, key=lambda m: m.envoye_at) if recus else None
        echecs = [m for m, _ in ms if m.statut == "echec"]
        attente = [(m, lot) for m, lot in ms if m.statut in ("file", "cours")]
        prochain = next((lot for _, lot in attente if lot.etat == "planifie"), None)
        apprenants.append({
            "id": a.id, "nom": a.nom, "email": a.email, "recus": len(recus), "echecs": len(echecs),
            "en_attente": len(attente), "programme_le": iso(prochain.planifie_at) if prochain else None,
            "dernier_le": iso(dernier.envoye_at) if dernier else None, "dernier_sujet": dernier.sujet if dernier else "",
            "derniere_erreur": echecs[-1].erreur if echecs else "",
            "etat": "echec" if echecs and (not dernier or echecs[-1].id > dernier.id) else
                    ("recu" if dernier else ("programme" if prochain else ("en_file" if attente else "jamais")))})
    return {
        "classe": {"id": c.ref, "nom": c.nom},
        "resume": {"lots": len(lots), "emails": len(rows), "envoyes": compte["envoye"], "echecs": compte["echec"],
                   "annules": compte["annule"], "en_file": compte["file"] + compte["cours"] - programmes,
                   "programmes": programmes,
                   "jamais": sum(1 for x in apprenants if x["etat"] == "jamais"),
                   "taux": round(100 * compte["envoye"] / (compte["envoye"] + compte["echec"]))
                   if compte["envoye"] + compte["echec"] else None},
        "lots": [Q.lot_out(x, details=False) for x in lots],
        "apprenants": apprenants,
    }


def _classe_formateur(db: Session, classe_id: str, user: User) -> Classe:
    c = db.scalar(select(Classe).where(Classe.ref == classe_id))
    if not c or not is_trainer(user, c):
        raise HTTPException(404, "Classe introuvable.")
    return c


@router.get("/classes/{classe_id}/rapport-envois")
def get_rapport(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Rapport d'envoi des e-mails de la classe (formateurs de la classe et administrateurs)."""
    return rapport_classe(db, _classe_formateur(db, classe_id, user))


@router.get("/classes/{classe_id}/rapport-envois.csv")
def rapport_csv(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Une ligne par e-mail : envoi groupé, destinataire, objet, état, essais, dates, erreur."""
    import csv
    import io
    import re

    from fastapi.responses import StreamingResponse

    from ..mailer import local
    c = _classe_formateur(db, classe_id, user)
    etats = {"envoye": "Envoyé", "echec": "Échec", "annule": "Annulé", "file": "En file", "cours": "En cours"}
    heure = lambda d: local(d).strftime("%d/%m/%Y %H:%M") if d else ""
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Envoi", "Créé le", "Programmé pour", "Destinataire", "Nom", "Objet", "État", "Essais", "Envoyé le",
                "Erreur"])
    for m, lot in _messages_classe(db, c.id):
        etat = "Programmé" if lot.etat == "planifie" and m.statut == "file" else etats.get(m.statut, m.statut)
        w.writerow([lot.libelle, heure(lot.created_at), heure(lot.planifie_at), m.destinataire, m.nom, m.sujet, etat,
                    m.essais, heure(m.envoye_at), m.erreur])
    nom = re.sub(r"[^\w-]+", "-", f"rapport-envois-{c.nom}").strip("-")
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": f'attachment; filename="{nom}.csv"'})
