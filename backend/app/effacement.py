"""Suppression définitive des salles de réunions et des sessions de classe, fichiers compris.

Une salle de réunion (ou une session) emporte avec elle : ses invitations, ses réunions et leurs présences, la salle
d'attente, ses enregistrements (fichiers MP4 compris), les fichiers partagés dans la discussion et les corrections
d'émargement. Les supports d'une classe sont effacés par la classe (routes/classes.py, effacer_classe).
"""
from __future__ import annotations

import logging
import shutil
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import (
    PresenceCorrection,
    Recording,
    Room,
    SessionLocal,
    SharedFile,
    WaitingEntry,
)

log = logging.getLogger("meet.effacement")


def effacer_seance(db: Session, r: Room) -> None:
    """Efface une salle de réunion ou une session et tout ce qui s'y rattache (sans valider la transaction)."""
    from .routes.files import files_dir
    dossier_rec = Path(get_settings().recordings.dossier)
    for rec in db.scalars(select(Recording).where(Recording.room_id == r.id)).all():
        if rec.fichier:
            (dossier_rec / rec.fichier).unlink(missing_ok=True)
        db.delete(rec)
    for m in r.meetings:
        shutil.rmtree(files_dir() / str(m.id), ignore_errors=True)
    for modele in (SharedFile, WaitingEntry, PresenceCorrection):
        for x in db.scalars(select(modele).where(modele.room_id == r.id)).all():
            db.delete(x)
    from .db import Sondage
    for x in db.scalars(select(Sondage).where(Sondage.room_id == r.id, Sondage.classe_id.is_(None))).all():
        db.delete(x)  # sondages d'une salle de réunion (ceux d'une classe restent dans la classe)
    db.flush()
    db.delete(r)          # invitations, réunions et présences : en cascade
    db.flush()


def effacer_salle(room_id: int) -> None:
    """Tâche de fond : efface définitivement une salle de réunion (déjà annulée par la route)."""
    db = SessionLocal()
    try:
        r = db.get(Room, room_id)
        if not r:
            return
        effacer_seance(db, r)
        db.commit()
        log.info("Salle de réunion %s supprimée définitivement", room_id)
    except Exception:
        db.rollback()
        log.exception("Suppression définitive de la salle de réunion %s", room_id)
        raise
    finally:
        db.close()
