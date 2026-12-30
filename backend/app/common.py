"""Fonctions partagées par les routes."""

from __future__ import annotations

from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import Meeting, Room, Setting, User


def iso(dt: datetime | None) -> str | None:
    return dt.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z") if dt else None


def parse_dt(value: str | None) -> datetime | None:
    if not value:
        return None
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise HTTPException(400, "La date doit préciser son fuseau horaire.")
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def active_meeting(db: Session, room: Room) -> Meeting | None:
    return db.scalar(select(Meeting).where(Meeting.room_id == room.id, Meeting.fin.is_(None))
                     .order_by(Meeting.id.desc()))


def room_status(db: Session, room: Room) -> str:
    if room.annule:
        return "annule"
    if active_meeting(db, room):
        return "en_cours"
    if room.type == "permanent":
        return "permanent"
    if room.type == "immediat":
        return "termine" if room.meetings else "immediat"
    if room.debut and room.meetings and all(m.fin for m in room.meetings):
        return "termine"
    return "programme"


def room_out(db: Session, room: Room, user: User | None = None, *, full: bool = False) -> dict:
    from .security import can_manage
    s = get_settings()
    m = active_meeting(db, room)
    manage = bool(user and can_manage(user, room))
    out = {
        "id": room.ref, "nom": room.nom, "description": room.description, "type": room.type,
        "debut": iso(room.debut), "duree_min": room.duree_min,
        "organisateur": {"id": room.owner.id, "nom": room.owner.nom},
        "statut": room_status(db, room),
        "en_cours_depuis": iso(m.debut) if m else None,
        "nb_presents": len([p for p in m.presences if not p.depart]) if m else 0,
        "nb_invites": len(room.invites),
        "invites_initiales": [initials(i.nom or i.email) for i in room.invites[:4]],
        "peut_gerer": manage,
        "enregistrement_en_cours": _recording_active(db, room),
        "arriere_plan": room.arriere_plan or "",
        "mode_cours": bool(room.mode_cours),
        "classe": ({"id": room.classe.ref, "nom": room.classe.nom, "numero": seance_numero(room)}
                   if room.classe_id and room.classe else None),
    }
    if manage or full:
        out.update({
            "salle_attente": room.salle_attente, "micros_coupes": room.micros_coupes,
            "partage_ecran_tous": room.partage_ecran_tous, "enregistrement_auto": room.enregistrement_auto,
            "max_participants": room.max_participants,
            "code_acces": room.code_acces, "lien": s.link("/i/" + room.invite_token),
            "invites": [{"id": i.id, "email": i.email, "nom": i.nom, "user_id": i.user_id,
                         "notifie": i.notifie_at is not None} for i in room.invites],
        })
    return out


def seance_numero(room: Room) -> int | None:
    """Numéro d'une session dans sa classe (ordre chronologique, sessions annulées exclues)."""
    if not room.classe:
        return None
    actives = [r for r in room.classe.seances if not r.annule]
    actives.sort(key=lambda r: (r.debut is None, r.debut, r.id))
    return next((i + 1 for i, r in enumerate(actives) if r.id == room.id), None)


def _recording_active(db: Session, room: Room) -> bool:
    from .db import Recording
    return db.scalar(select(Recording.id).where(Recording.room_id == room.id, Recording.statut == "en_cours")) is not None


def initials(text: str) -> str:
    parts = [p for p in text.replace(".", " ").replace("@", " ").split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


def _bool(v) -> bool:
    return str(v).lower() in ("1", "true", "oui")


# Réglages modifiables par l'administrateur (valeurs par défaut : meet.yaml)
SETTING_KEYS = {
    "max_participants_par_salon": int,
    "salons_simultanes": int,
    "duree_max_heures": int,
    "salle_attente_obligatoire": lambda v: str(v).lower() in ("1", "true", "oui"),
    "rappel_minutes": int,
    "effets_flou": _bool,
    "effets_catalogue": _bool,
    "effets_image_perso": _bool,
    "flou_externes_defaut": _bool,
}


def get_runtime(db: Session) -> dict:
    d = get_settings().defaults
    out = {k: getattr(d, k) for k in SETTING_KEYS}
    for row in db.scalars(select(Setting)):
        if row.key in SETTING_KEYS:
            out[row.key] = SETTING_KEYS[row.key](row.value)
    return out


def set_runtime(db: Session, values: dict) -> None:
    for k, v in values.items():
        if k not in SETTING_KEYS or v is None:
            continue
        val = SETTING_KEYS[k](v)
        row = db.get(Setting, k)
        if row:
            row.value = str(val)
        else:
            db.add(Setting(key=k, value=str(val)))
