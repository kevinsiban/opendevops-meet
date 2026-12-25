"""Fichiers partagés dans la discussion d'une réunion.

Accès réservé aux participants de la réunion en cours : la requête porte le jeton
LiveKit du participant (en-tête Authorization), vérifié avec la clé du serveur.
Les invités externes, qui n'ont pas de compte, peuvent donc aussi partager.
Les fichiers sont supprimés 24 heures après la fin de la réunion.
"""

from __future__ import annotations

import logging
import re
import shutil
from datetime import timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import active_meeting, iso
from ..config import get_settings
from ..db import Meeting, Room, SessionLocal, SharedFile, get_db, utcnow
from ..livekit_client import get_livekit

router = APIRouter(prefix="/api/meeting-files", tags=["fichiers"])
log = logging.getLogger("meet.files")

MAX_BYTES = 25 * 1024 * 1024
RETENTION = timedelta(hours=24)


def files_dir() -> Path:
    return Path(get_settings().data_dir) / "fichiers"


def _participant(authorization: str | None, db: Session) -> tuple[Room, str, str]:
    """Renvoie (salon, identité, nom) à partir du jeton LiveKit du participant."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Jeton de réunion manquant.")
    try:
        claims = get_livekit().verify_token(authorization.split(" ", 1)[1].strip())
    except Exception:
        raise HTTPException(401, "Jeton de réunion invalide ou expiré.") from None
    room_name = claims.video.room if claims.video else ""
    room = db.scalar(select(Room).where(Room.lk_room == room_name)) if room_name else None
    if not room or not claims.video.room_join:
        raise HTTPException(403, "Ce jeton ne donne pas accès à cette réunion.")
    return room, claims.identity, claims.name or claims.identity


def _safe_name(name: str) -> str:
    name = Path(name or "fichier").name
    name = re.sub(r"[\x00-\x1f\\/:*?\"<>|]+", "_", name).strip(" .")
    return (name or "fichier")[:180]


@router.post("", status_code=201)
async def upload(fichier: UploadFile, authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    room, identity, nom = _participant(authorization, db)
    m = active_meeting(db, room)
    if not m:
        raise HTTPException(409, "La réunion n'est pas en cours.")
    sf = SharedFile(room_id=room.id, meeting_id=m.id, nom=_safe_name(fichier.filename),
                    type=(fichier.content_type or "application/octet-stream")[:120], auteur=nom)
    folder = files_dir() / str(m.id)
    folder.mkdir(parents=True, exist_ok=True)
    db.add(sf)
    db.flush()
    dest = folder / sf.id
    size = 0
    with dest.open("wb") as out:
        while chunk := await fichier.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_BYTES:
                out.close()
                dest.unlink(missing_ok=True)
                db.rollback()
                raise HTTPException(413, f"Fichier trop volumineux : {MAX_BYTES // (1024 * 1024)} Mo au maximum.")
            out.write(chunk)
    sf.taille = size
    db.commit()
    log.info("Fichier partagé dans « %s » par %s : %s (%s octets)", room.nom, identity, sf.nom, size)
    return {"id": sf.id, "nom": sf.nom, "taille": sf.taille, "type": sf.type, "auteur": sf.auteur, "date": iso(sf.created_at)}


@router.get("/{file_id}")
def download(file_id: str, authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    room, _, _ = _participant(authorization, db)
    sf = db.get(SharedFile, file_id)
    path = files_dir() / str(sf.meeting_id) / sf.id if sf else None
    if not sf or sf.room_id != room.id or not path.is_file():
        raise HTTPException(404, "Fichier introuvable ou expiré.")
    return FileResponse(path, media_type="application/octet-stream", filename=sf.nom,
                        headers={"X-Content-Type-Options": "nosniff"})


def purge_files() -> int:
    """Supprime les fichiers des réunions terminées depuis plus de 24 heures."""
    db = SessionLocal()
    n = 0
    try:
        limit = utcnow() - RETENTION
        meetings = db.scalars(select(Meeting).where(Meeting.fin.is_not(None), Meeting.fin < limit)).all()
        for m in meetings:
            rows = db.scalars(select(SharedFile).where(SharedFile.meeting_id == m.id)).all()
            if not rows:
                continue
            shutil.rmtree(files_dir() / str(m.id), ignore_errors=True)
            for r in rows:
                db.delete(r)
                n += 1
        db.commit()
    finally:
        db.close()
    return n
