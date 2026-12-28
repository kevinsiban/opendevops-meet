"""Notifications par e-mail, lancées en tâche de fond."""

from __future__ import annotations

import logging

from . import mailer
from .db import Room, SessionLocal, utcnow

log = logging.getLogger("meet.mail")


def notify_room(room_id: int, kind: str, invite_ids: list[int] | None = None,
                extra: list[tuple[str, str]] | None = None) -> None:
    """kind : invitation | modification | annulation | rappel | demarrage.
    invite_ids : limiter aux invités indiqués ; extra : (email, nom) hors liste (ex. invités retirés)."""
    db = SessionLocal()
    try:
        room = db.get(Room, room_id)
        if not room:
            return
        log.info("Notification « %s » du salon %s : %s invité(s)", kind, room_id,
                 len(room.invites) if invite_ids is None else len(invite_ids))
        for inv in room.invites:
            if invite_ids is not None and inv.id not in invite_ids:
                continue
            if mailer.invitation(room, inv.email, inv.nom, kind) and kind in ("invitation", "modification"):
                inv.notifie_at = utcnow()
        for email, nom in extra or []:
            mailer.invitation(room, email, nom, kind)
        db.commit()
    finally:
        db.close()
