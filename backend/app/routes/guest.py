"""Invités externes : lien d'invitation + code d'accès, puis salle d'attente."""

from __future__ import annotations

import hmac

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import active_meeting, iso, room_status
from ..config import get_settings
from ..db import Room, User, WaitingEntry, get_db, new_token
from ..livekit_client import make_token
from ..security import can_manage, current_user_optional, is_invited

router = APIRouter(prefix="/api/invitation", tags=["invités"])

MAX_TRIES = 8
_tries: dict[str, int] = {}  # tentatives de code par lien (mémoire du processus)


class GuestIn(BaseModel):
    nom: str = Field(min_length=2, max_length=80)
    code: str = ""


def _room(db: Session, token: str) -> Room:
    room = db.scalar(select(Room).where(Room.invite_token == token))
    if not room or room.annule:
        raise HTTPException(404, "Ce lien d'invitation n'est pas valable.")
    return room


@router.get("/{token}")
def info(token: str, db: Session = Depends(get_db), user: User | None = Depends(current_user_optional)):
    room = _room(db, token)
    m = active_meeting(db, room)
    return {
        "nom": room.nom, "description": room.description, "organisateur": room.owner.nom,
        "debut": iso(room.debut), "duree_min": room.duree_min, "statut": room_status(db, room),
        "demarre": m is not None, "nb_presents": len([p for p in m.presences if not p.depart]) if m else 0,
        "arriere_plan": room.arriere_plan or "",
        # un membre connecté et invité (ou l'organisateur) passe par son compte, sans code
        "compte": ({"room_id": room.ref, "gerer": can_manage(user, room)}
                   if user and (can_manage(user, room) or is_invited(user, room)) else None),
    }


@router.post("/{token}/demande")
def ask(token: str, data: GuestIn, db: Session = Depends(get_db)):
    room = _room(db, token)
    if _tries.get(token, 0) >= MAX_TRIES:
        raise HTTPException(429, "Trop de codes erronés pour ce lien. Demandez un nouveau lien à l'organisateur.")
    if not hmac.compare_digest(data.code.strip(), room.code_acces):
        _tries[token] = _tries.get(token, 0) + 1
        raise HTTPException(403, "Code d'accès incorrect.")
    _tries.pop(token, None)
    m = active_meeting(db, room)
    if not m:
        raise HTTPException(409, "La réunion n'a pas encore commencé. Réessayez quand l'organisateur l'aura démarrée.")
    entry = WaitingEntry(room_id=room.id, meeting_id=m.id, nom=data.nom.strip(),
                         statut="attente" if room.salle_attente else "admis")
    db.add(entry)
    db.commit()
    return _status(db, room, entry)


@router.get("/{token}/demande/{ticket}")
def status(token: str, ticket: str, db: Session = Depends(get_db)):
    room = _room(db, token)
    entry = db.scalar(select(WaitingEntry).where(WaitingEntry.ticket == ticket, WaitingEntry.room_id == room.id))
    if not entry:
        raise HTTPException(404, "Demande introuvable.")
    return _status(db, room, entry)


def _status(db: Session, room: Room, entry: WaitingEntry) -> dict:
    m = active_meeting(db, room)
    if entry.statut == "admis" and m and m.id == entry.meeting_id:
        identity = f"invite-{entry.id}-{new_token(4)}"
        return {"statut": "admis", "ticket": entry.ticket, "token": make_token(room, identity, entry.nom, admin=False),
                "url": get_settings().ws_url, "salon": {"en_cours_depuis": iso(m.debut), "arriere_plan": room.arriere_plan or "",
                                                        "mode_cours": bool(room.mode_cours)}, "externe": True}
    if entry.statut == "attente" and m and m.id == entry.meeting_id:
        return {"statut": "attente", "ticket": entry.ticket}
    return {"statut": "refuse", "ticket": entry.ticket}
