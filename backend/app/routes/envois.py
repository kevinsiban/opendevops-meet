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
def list_envois(classe_id: int | None = None, room_id: int | None = None, actifs: bool = False,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Derniers envois d'une classe ou d'une salle de réunion (ou les miens) ; actifs : en cours ou en pause."""
    q = select(EnvoiLot).order_by(EnvoiLot.id.desc()).limit(20)
    if classe_id:
        q = q.where(EnvoiLot.classe_id == classe_id)
    elif room_id:
        q = q.where(EnvoiLot.room_id == room_id)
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
