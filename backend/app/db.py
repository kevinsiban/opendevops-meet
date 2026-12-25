"""Base de données SQLite et modèles."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (Boolean, DateTime, ForeignKey, Integer, String, Text,
                        create_engine, event)
from sqlalchemy.orm import (DeclarativeBase, Mapped, mapped_column,
                            relationship, sessionmaker)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_token(n: int = 24) -> str:
    return secrets.token_urlsafe(n)


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


class Base(DeclarativeBase):
    pass


ROLES = ("membre", "organisateur", "admin")


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    identifiant: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    nom: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    role: Mapped[str] = mapped_column(String(20), default="membre")
    actif: Mapped[bool] = mapped_column(Boolean, default=True)
    password_hash: Mapped[str | None] = mapped_column(String(300), nullable=True)
    activation_token: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    activation_expire: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    @property
    def statut(self) -> str:
        if not self.actif:
            return "desactive"
        return "actif" if self.password_hash else "invitation"


class Room(Base):
    __tablename__ = "rooms"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    type: Mapped[str] = mapped_column(String(20), default="programme")  # permanent | programme | immediat
    debut: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)  # UTC
    duree_min: Mapped[int] = mapped_column(Integer, default=60)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    salle_attente: Mapped[bool] = mapped_column(Boolean, default=True)
    micros_coupes: Mapped[bool] = mapped_column(Boolean, default=True)
    partage_ecran_tous: Mapped[bool] = mapped_column(Boolean, default=True)
    enregistrement_auto: Mapped[bool] = mapped_column(Boolean, default=False)
    max_participants: Mapped[int] = mapped_column(Integer, default=20)
    code_acces: Mapped[str] = mapped_column(String(12), default=new_code)
    invite_token: Mapped[str] = mapped_column(String(80), unique=True, index=True, default=new_token)
    lk_room: Mapped[str] = mapped_column(String(80), unique=True, default=lambda: "salon-" + new_token(9))
    annule: Mapped[bool] = mapped_column(Boolean, default=False)
    rappel_envoye: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    owner: Mapped[User] = relationship()
    invites: Mapped[list["RoomInvite"]] = relationship(back_populates="room", cascade="all, delete-orphan")
    meetings: Mapped[list["Meeting"]] = relationship(back_populates="room", cascade="all, delete-orphan")


class RoomInvite(Base):
    __tablename__ = "room_invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    email: Mapped[str] = mapped_column(String(200))
    nom: Mapped[str] = mapped_column(String(160), default="")
    notifie_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    room: Mapped[Room] = relationship(back_populates="invites")
    user: Mapped[User | None] = relationship()


class Meeting(Base):
    """Une séance : du démarrage par l'organisateur jusqu'à la fin."""
    __tablename__ = "meetings"
    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    debut: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    fin: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    demarre_par: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    room: Mapped[Room] = relationship(back_populates="meetings")
    presences: Mapped[list["Attendance"]] = relationship(back_populates="meeting", cascade="all, delete-orphan")


class Attendance(Base):
    __tablename__ = "attendance"
    id: Mapped[int] = mapped_column(primary_key=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id"), index=True)
    identity: Mapped[str] = mapped_column(String(120))
    nom: Mapped[str] = mapped_column(String(160))
    arrivee: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    depart: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    meeting: Mapped[Meeting] = relationship(back_populates="presences")


class WaitingEntry(Base):
    """Invité qui attend d'être admis par l'organisateur."""
    __tablename__ = "waiting"
    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id"))
    nom: Mapped[str] = mapped_column(String(160))
    ticket: Mapped[str] = mapped_column(String(80), unique=True, default=new_token)
    statut: Mapped[str] = mapped_column(String(20), default="attente")  # attente | admis | refuse
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Recording(Base):
    """Enregistrement d'une séance (LiveKit Egress), conservé au plus 7 jours."""
    __tablename__ = "recordings"
    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id"), index=True)
    egress_id: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    statut: Mapped[str] = mapped_column(String(20), default="en_cours")  # en_cours | termine | echec | expire
    fichier: Mapped[str | None] = mapped_column(String(300), nullable=True)  # nom du fichier dans le dossier des enregistrements
    taille: Mapped[int] = mapped_column(Integer, default=0)
    debut: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    fin: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    expire_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    demarre_par: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)

    room: Mapped[Room] = relationship()
    meeting: Mapped[Meeting] = relationship()


class SharedFile(Base):
    """Fichier partagé dans la discussion d'une réunion (supprimé 24 h après la fin)."""
    __tablename__ = "shared_files"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_token(18))
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    meeting_id: Mapped[int] = mapped_column(ForeignKey("meetings.id"), index=True)
    nom: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    taille: Mapped[int] = mapped_column(Integer, default=0)
    auteur: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Event(Base):
    """Journal d'activité affiché dans le tableau de bord."""
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    kind: Mapped[str] = mapped_column(String(30))
    texte: Mapped[str] = mapped_column(String(300))


class Setting(Base):
    """Réglages modifiables par un administrateur (valeurs par défaut : meet.yaml)."""
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(String(200))


_engine = None
SessionLocal = sessionmaker(expire_on_commit=False)


def init_db(database_url: str) -> None:
    global _engine
    if database_url.startswith("sqlite:///"):
        Path(database_url.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)
    _engine = create_engine(database_url, connect_args={"check_same_thread": False}
                            if database_url.startswith("sqlite") else {})
    if database_url.startswith("sqlite"):
        @event.listens_for(_engine, "connect")
        def _pragma(conn, _):
            cur = conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()
    SessionLocal.configure(bind=_engine)
    Base.metadata.create_all(_engine)


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def log_event(db, kind: str, texte: str) -> None:
    db.add(Event(kind=kind, texte=texte[:300]))
