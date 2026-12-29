"""Événements envoyés par LiveKit : présence des participants et fin des salles de réunions."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import Attendance, Meeting, Room, get_db, log_event, utcnow
from ..livekit_client import get_livekit
from .recordings import on_egress_event

router = APIRouter(tags=["livekit"])
log = logging.getLogger("meet.webhook")


@router.post("/api/livekit/webhook")
async def webhook(request: Request, db: Session = Depends(get_db)):
    body = (await request.body()).decode()
    auth = request.headers.get("Authorization", "")
    try:
        ev = get_livekit().verify_webhook(body, auth)
    except Exception:
        raise HTTPException(401, "Signature invalide.")
    if ev.event.startswith("egress_"):
        on_egress_event(db, ev.event, ev.egress_info)
        db.commit()
        return {"ok": True}
    room = db.scalar(select(Room).where(Room.lk_room == ev.room.name)) if ev.room.name else None
    if not room:
        return {"ok": True}
    m = db.scalar(select(Meeting).where(Meeting.room_id == room.id, Meeting.fin.is_(None)).order_by(Meeting.id.desc()))
    if not m:
        return {"ok": True}
    p = ev.participant
    if ev.event == "participant_joined":
        db.add(Attendance(meeting_id=m.id, identity=p.identity, nom=p.name or p.identity))
        if p.identity.startswith("invite-"):
            log_event(db, "invite", f"{p.name} (invité) a rejoint « {room.nom} »")
    elif ev.event == "participant_left":
        a = db.scalar(select(Attendance).where(Attendance.meeting_id == m.id, Attendance.identity == p.identity,
                                               Attendance.depart.is_(None)).order_by(Attendance.id.desc()))
        if a:
            a.depart = utcnow()
    elif ev.event == "room_finished":
        m.fin = utcnow()
        for a in m.presences:
            a.depart = a.depart or m.fin
        log_event(db, "reunion", f"Fin de la réunion « {room.nom} »")
    db.commit()
    return {"ok": True}
