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
        if room.classe_id and room.classe:
            # séance d'une classe : chaque apprenant reçoit son lien (compte ou lien personnel)
            for a in room.classe.apprenants:
                if invite_ids is None or a.id in invite_ids:
                    mailer.seance(room, a, kind)
            db.commit()
            return
        log.info("Notification « %s » de la salle de réunion %s : %s invité(s)", kind, room_id,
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


def notify_classe(classe_id: int, apprenant_ids: list[int] | None = None) -> None:
    """Inscription à une classe : e-mail avec le lien personnel et le calendrier des séances."""
    from .db import Classe
    db = SessionLocal()
    try:
        classe = db.get(Classe, classe_id)
        if not classe:
            return
        for a in classe.apprenants:
            if apprenant_ids is not None and a.id not in apprenant_ids:
                continue
            if mailer.inscription_classe(classe, a):
                a.notifie_at = utcnow()
        db.commit()
    finally:
        db.close()
