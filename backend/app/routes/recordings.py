"""Enregistrements : démarrage et arrêt par l'organisateur, téléchargement pendant
la durée de conservation (7 jours au plus), puis suppression automatique du fichier."""

from __future__ import annotations

import logging
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from livekit import api
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import active_meeting, iso
from ..config import get_settings
from ..db import Recording, Room, SessionLocal, User, get_db, log_event, utcnow
from ..livekit_client import get_livekit
from ..security import can_manage, current_user, learner_of

router = APIRouter(prefix="/api", tags=["enregistrements"])
log = logging.getLogger("meet.recordings")


def recording_out(r: Recording) -> dict:
    disponible = r.statut == "termine" and r.fichier is not None
    return {"id": r.id, "statut": r.statut, "debut": iso(r.debut), "fin": iso(r.fin),
            "taille": r.taille, "expire_le": iso(r.expire_at), "disponible": disponible,
            "lien": f"/api/recordings/{r.id}/download" if disponible else None}


def active_recording(db: Session, room: Room) -> Recording | None:
    return db.scalar(select(Recording).where(Recording.room_id == room.id, Recording.statut == "en_cours"))


def _managed(db: Session, room_id: str, user: User) -> Room:
    room = db.scalar(select(Room).where(Room.ref == room_id))
    if not room or room.annule or not can_manage(user, room):
        raise HTTPException(404, "Salle de réunion introuvable.")
    return room


async def start_for(db: Session, room: Room, user: User | None) -> Recording:
    m = active_meeting(db, room)
    if not m:
        raise HTTPException(409, "Démarrez d'abord la réunion.")
    existing = active_recording(db, room)
    if existing:
        return existing
    try:
        egress_id = await get_livekit().start_recording(room)
    except Exception as e:
        log.exception("Démarrage de l'enregistrement impossible")
        raise HTTPException(502, "Le service d'enregistrement ne répond pas. Vérifiez le conteneur « egress ».") from e
    rec = Recording(room_id=room.id, meeting_id=m.id, egress_id=egress_id, demarre_par=user.id if user else None)
    db.add(rec)
    log_event(db, "reunion", f"Enregistrement démarré dans « {room.nom} »")
    db.commit()
    return rec


async def stop_for(db: Session, room: Room) -> None:
    rec = active_recording(db, room)
    if rec:
        await get_livekit().stop_recording(rec.egress_id)
        # le webhook « egress_ended » complète le fichier, la taille et la date d'expiration


@router.post("/rooms/{room_id}/recording/start")
async def start(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = _managed(db, room_id, user)
    return recording_out(await start_for(db, room, user))


@router.post("/rooms/{room_id}/recording/stop")
async def stop(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = _managed(db, room_id, user)
    await stop_for(db, room)
    return {"ok": True}


@router.get("/rooms/{room_id}/recordings")
def list_for_room(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = _managed(db, room_id, user)
    rows = db.scalars(select(Recording).where(Recording.room_id == room.id).order_by(Recording.id.desc()))
    return [recording_out(r) for r in rows]


@router.get("/recordings/{rec_id}/download")
def download(rec_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Téléchargement réservé à l'organisateur de la salle de réunion et aux administrateurs ;
    pour une session de classe, aussi aux apprenants inscrits (même durée de conservation)."""
    rec = db.get(Recording, rec_id)
    if not rec:
        raise HTTPException(404, "Enregistrement introuvable.")
    apprenant = rec.room.classe_id is not None and rec.room.classe is not None and learner_of(user, rec.room.classe)
    if apprenant:
        from ..affectation import suit
        apprenant = suit(apprenant, rec.room)  # rediffusion : seulement des sessions affectées
    if not (can_manage(user, rec.room) or apprenant):
        raise HTTPException(404, "Enregistrement introuvable.")
    return send_recording(rec)


def send_recording(rec: Recording) -> FileResponse:
    if rec.statut == "expire" or (rec.expire_at and rec.expire_at <= utcnow()):
        raise HTTPException(410, "Cet enregistrement a dépassé sa durée de conservation et a été supprimé.")
    if rec.statut != "termine" or not rec.fichier:
        raise HTTPException(409, "L'enregistrement n'est pas encore disponible.")
    path = Path(get_settings().recordings.dossier) / rec.fichier
    if not path.is_file():
        raise HTTPException(404, "Le fichier n'est plus sur le serveur.")
    nom = f"{rec.room.nom} - {rec.debut:%Y-%m-%d %Hh%M}.mp4".replace("/", "-")
    return FileResponse(path, media_type="video/mp4", filename=nom)


def on_egress_event(db: Session, event: str, info) -> None:
    """Appelé par le webhook LiveKit (egress_started, egress_updated, egress_ended)."""
    rec = db.scalar(select(Recording).where(Recording.egress_id == info.egress_id))
    if not rec or event != "egress_ended":
        return
    s = get_settings()
    rec.fin = utcnow()
    files = list(info.file_results)
    if info.status == api.EgressStatus.EGRESS_COMPLETE and files:
        rec.statut = "termine"
        rec.fichier = Path(files[0].filename).name
        rec.taille = int(files[0].size)
        rec.expire_at = rec.fin + timedelta(days=s.recordings.conservation_jours)
        log_event(db, "reunion", f"Enregistrement de « {rec.room.nom} » disponible {s.recordings.conservation_jours} jours")
    else:
        rec.statut = "echec"
        log_event(db, "reunion", f"Échec de l'enregistrement de « {rec.room.nom} »")


def purge_expired() -> int:
    """Supprime les fichiers dont la durée de conservation est passée."""
    s = get_settings()
    db = SessionLocal()
    n = 0
    try:
        rows = db.scalars(select(Recording).where(Recording.statut == "termine", Recording.expire_at <= utcnow())).all()
        for r in rows:
            if r.fichier:
                try:
                    (Path(s.recordings.dossier) / r.fichier).unlink(missing_ok=True)
                except OSError:
                    log.exception("Suppression impossible : %s", r.fichier)
                    continue
            r.statut = "expire"
            n += 1
        db.commit()
    finally:
        db.close()
    return n
