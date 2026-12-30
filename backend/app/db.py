"""Base de données SQLite et modèles."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import (Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint,
                        create_engine, event, inspect, text)
from sqlalchemy.orm import (DeclarativeBase, Mapped, mapped_column,
                            relationship, sessionmaker)


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_token(n: int = 24) -> str:
    return secrets.token_urlsafe(n)


REF_ALPHABET = "abcdefghijklmnopqrstuvwxyz0123456789"


def new_ref(n: int = 22) -> str:
    """Identifiant public d'une classe dans les adresses : 22 caractères aléatoires (environ 113 bits),
    impossible à deviner à partir d'une autre classe."""
    return "".join(secrets.choice(REF_ALPHABET) for _ in range(n))


def new_code() -> str:
    return f"{secrets.randbelow(10**6):06d}"


class Base(DeclarativeBase):
    pass


ROLES = ("membre", "organisateur", "formateur", "admin")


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
    # identifiant public (adresses /salons/<ref>, /reunion/<ref> et API) : le numéro interne n'est jamais montré
    ref: Mapped[str] = mapped_column(String(32), unique=True, index=True, default=new_ref)
    lk_room: Mapped[str] = mapped_column(String(80), unique=True, default=lambda: "salon-" + new_token(9))
    annule: Mapped[bool] = mapped_column(Boolean, default=False)
    rappel_envoye: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    # Session d'une classe virtuelle (None pour une salle de réunion ordinaire)
    classe_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id"), nullable=True, index=True)
    # Mode cours : seuls les formateurs publient ; un apprenant parle quand on lui donne la parole
    mode_cours: Mapped[bool] = mapped_column(Boolean, default=False)
    # Arrière-plan proposé à l'arrivée : "" | flou-leger | flou-fort | image:<id>
    arriere_plan: Mapped[str] = mapped_column(String(40), default="")
    # Session d'une classe : réservée à un groupe (None : tous), nombre de places des apprenants (None : sans limite)
    groupe_id: Mapped[int | None] = mapped_column(ForeignKey("classe_groupes.id", ondelete="SET NULL"), nullable=True)
    places: Mapped[int | None] = mapped_column(Integer, nullable=True)

    owner: Mapped[User] = relationship()
    classe: Mapped["Classe | None"] = relationship(back_populates="seances")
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
    """Une session : du démarrage par l'organisateur jusqu'à la fin."""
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
    # apprenant d'une classe venu par son lien personnel sans le code : sa présence est comptée à son nom
    apprenant_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Recording(Base):
    """Enregistrement d'une session (LiveKit Egress), conservé au plus 7 jours."""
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


class Classe(Base):
    """Classe virtuelle : formateurs, apprenants (comptes ou externes) et sessions (des salles de réunions)."""
    __tablename__ = "classes"
    id: Mapped[int] = mapped_column(primary_key=True)
    # identifiant public (adresses /classes/<ref> et API) : le numéro interne n'est jamais montré
    ref: Mapped[str] = mapped_column(String(32), unique=True, index=True, default=new_ref)
    nom: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text, default="")
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    seuil_presence: Mapped[int] = mapped_column(Integer, default=75)  # % de la session pour être « présent »
    enregistrement_auto: Mapped[bool] = mapped_column(Boolean, default=True)
    arriere_plan: Mapped[str] = mapped_column(String(40), default="")
    archivee: Mapped[bool] = mapped_column(Boolean, default=False)
    # Affectation par session : False = chaque apprenant suit toutes les sessions (classes créées avant) ;
    # True = un apprenant ne voit, ne rejoint et n'est compté que pour les sessions qui lui sont affectées.
    affectation: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    owner: Mapped[User] = relationship()
    formateurs: Mapped[list["ClasseFormateur"]] = relationship(back_populates="classe", cascade="all, delete-orphan")
    apprenants: Mapped[list["ClasseApprenant"]] = relationship(back_populates="classe", cascade="all, delete-orphan",
                                                               order_by="ClasseApprenant.nom")
    seances: Mapped[list[Room]] = relationship(back_populates="classe", order_by="Room.debut")
    groupes: Mapped[list[ClasseGroupe]] = relationship(back_populates="classe", cascade="all, delete-orphan",
                                                          order_by="ClasseGroupe.nom")


class ClasseGroupe(Base):
    """Groupe d'apprenants d'une classe (A, B…) : donne les sessions par défaut de ses apprenants."""
    __tablename__ = "classe_groupes"
    id: Mapped[int] = mapped_column(primary_key=True)
    classe_id: Mapped[int] = mapped_column(ForeignKey("classes.id"), index=True)
    nom: Mapped[str] = mapped_column(String(40))
    libelle: Mapped[str] = mapped_column(String(120), default="")

    classe: Mapped[Classe] = relationship(back_populates="groupes")


class ClasseFormateur(Base):
    """Co-formateur d'une classe (le créateur l'est d'office)."""
    __tablename__ = "classe_formateurs"
    id: Mapped[int] = mapped_column(primary_key=True)
    classe_id: Mapped[int] = mapped_column(ForeignKey("classes.id"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"))

    classe: Mapped[Classe] = relationship(back_populates="formateurs")
    user: Mapped[User] = relationship()


class ClasseApprenant(Base):
    """Apprenant inscrit : compte Meet (user_id) ou externe, reconnu par son lien personnel (token)."""
    __tablename__ = "classe_apprenants"
    id: Mapped[int] = mapped_column(primary_key=True)
    classe_id: Mapped[int] = mapped_column(ForeignKey("classes.id"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    email: Mapped[str] = mapped_column(String(200))
    nom: Mapped[str] = mapped_column(String(160), default="")
    organisation: Mapped[str] = mapped_column(String(160), default="")
    groupe_id: Mapped[int | None] = mapped_column(ForeignKey("classe_groupes.id", ondelete="SET NULL"), nullable=True)
    token: Mapped[str] = mapped_column(String(80), unique=True, index=True, default=lambda: new_token(24))
    notifie_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # ses sessions ont changé depuis le dernier e-mail : à prévenir (« Enregistrer et prévenir »)
    a_prevenir: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    classe: Mapped[Classe] = relationship(back_populates="apprenants")
    user: Mapped[User | None] = relationship()
    groupe: Mapped[ClasseGroupe | None] = relationship()
    affectations: Mapped[list[ClasseAffectation]] = relationship(back_populates="apprenant",
                                                                   cascade="all, delete-orphan")

    @property
    def identity(self) -> str:
        """Identité LiveKit : celle du compte, ou « a<id> » pour un externe."""
        return f"u{self.user_id}" if self.user_id else f"a{self.id}"


class ClasseAffectation(Base):
    """Affectation d'un apprenant à une session : affecté, ou en liste d'attente (session complète).
    source « groupe » : vient du groupe (recalculée quand le groupe ou la session change) ; « manuel » : choisie."""
    __tablename__ = "classe_affectations"
    __table_args__ = (UniqueConstraint("apprenant_id", "room_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    apprenant_id: Mapped[int] = mapped_column(ForeignKey("classe_apprenants.id", ondelete="CASCADE"), index=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"), index=True)
    statut: Mapped[str] = mapped_column(String(10), default="affecte")  # affecte | attente
    source: Mapped[str] = mapped_column(String(10), default="groupe")   # groupe | manuel
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    apprenant: Mapped[ClasseApprenant] = relationship(back_populates="affectations")


class EnvoiLot(Base):
    """Lot d'e-mails d'une classe ou d'une salle de réunion, envoyé par la file d'envoi (mailqueue.py)."""
    __tablename__ = "envoi_lots"
    id: Mapped[int] = mapped_column(primary_key=True)
    libelle: Mapped[str] = mapped_column(String(200))
    classe_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="SET NULL"), nullable=True, index=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True, index=True)
    cree_par: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    priorite: Mapped[str] = mapped_column(String(10), default="normal")  # urgent | normal
    etat: Mapped[str] = mapped_column(String(12), default="en_cours")    # planifie | en_cours | pause | annule | termine
    # envoi programmé : part à cette heure (UTC) ; le contenu est recalculé au départ (modele)
    planifie_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    modele: Mapped[str] = mapped_column(String(20), default="")  # inscription | sessions (e-mails d'une classe)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    fin_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    messages: Mapped[list[EnvoiMessage]] = relationship(back_populates="lot", cascade="all, delete-orphan",
                                                          order_by="EnvoiMessage.id")


class EnvoiMessage(Base):
    """Un e-mail de la file : contenu complet, état et essais. La base fait foi ; Redis ne porte que la file."""
    __tablename__ = "envoi_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    lot_id: Mapped[int] = mapped_column(ForeignKey("envoi_lots.id", ondelete="CASCADE"), index=True)
    destinataire: Mapped[str] = mapped_column(String(200))
    nom: Mapped[str] = mapped_column(String(160), default="")
    sujet: Mapped[str] = mapped_column(String(300))
    texte: Mapped[str] = mapped_column(Text)
    html: Mapped[str | None] = mapped_column(Text, nullable=True)
    ics: Mapped[str | None] = mapped_column(Text, nullable=True)
    ics_methode: Mapped[str | None] = mapped_column(String(10), nullable=True)
    statut: Mapped[str] = mapped_column(String(10), default="file", index=True)  # file | cours | envoye | echec | annule
    essais: Mapped[int] = mapped_column(Integer, default=0)
    erreur: Mapped[str] = mapped_column(String(300), default="")
    cible: Mapped[str] = mapped_column(String(40), default="")  # invite:<id> | apprenant:<id> : « notifié » à l'envoi
    prochain_essai: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    envoye_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    lot: Mapped[EnvoiLot] = relationship(back_populates="messages")


class Sondage(Base):
    """Question posée pendant une session (ou une réunion) : préparée dans la classe ou créée sur le moment."""
    __tablename__ = "sondages"
    id: Mapped[int] = mapped_column(primary_key=True)
    classe_id: Mapped[int | None] = mapped_column(ForeignKey("classes.id", ondelete="CASCADE"), nullable=True, index=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id", ondelete="SET NULL"), nullable=True, index=True)
    question: Mapped[str] = mapped_column(String(300))
    type: Mapped[str] = mapped_column(String(10), default="unique")   # unique | multiple | texte
    options: Mapped[str] = mapped_column(Text, default="[]")          # JSON : libellés des choix
    anonyme: Mapped[bool] = mapped_column(Boolean, default=False)
    duree_s: Mapped[int | None] = mapped_column(Integer, nullable=True)  # compte à rebours ; None : sans limite
    etat: Mapped[str] = mapped_column(String(10), default="brouillon")  # brouillon | ouvert | ferme
    montrer: Mapped[bool] = mapped_column(Boolean, default=False)       # résultats montrés aux participants
    ouvert_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    ferme_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    cree_par: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    room: Mapped[Room | None] = relationship()  # session (ou réunion) où il a été posé
    reponses: Mapped[list["SondageReponse"]] = relationship(back_populates="sondage", cascade="all, delete-orphan",
                                                            order_by="SondageReponse.id")


class SondageReponse(Base):
    """Réponse d'un participant (une par participant ; modifiable tant que le sondage est ouvert)."""
    __tablename__ = "sondage_reponses"
    __table_args__ = (UniqueConstraint("sondage_id", "identity"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    sondage_id: Mapped[int] = mapped_column(ForeignKey("sondages.id", ondelete="CASCADE"), index=True)
    identity: Mapped[str] = mapped_column(String(80))
    nom: Mapped[str] = mapped_column(String(160), default="")
    choix: Mapped[str] = mapped_column(String(200), default="[]")  # JSON : numéros des choix
    texte: Mapped[str] = mapped_column(String(1000), default="")
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    sondage: Mapped[Sondage] = relationship(back_populates="reponses")


class ClasseSupport(Base):
    """Support de cours déposé par un formateur, visible des apprenants pendant toute la classe."""
    __tablename__ = "classe_supports"
    id: Mapped[str] = mapped_column(String(40), primary_key=True, default=lambda: new_token(18))
    classe_id: Mapped[int] = mapped_column(ForeignKey("classes.id"), index=True)
    room_id: Mapped[int | None] = mapped_column(ForeignKey("rooms.id"), nullable=True)
    nom: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(120), default="application/octet-stream")
    taille: Mapped[int] = mapped_column(Integer, default=0)
    auteur: Mapped[str] = mapped_column(String(160), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class PresenceCorrection(Base):
    """Statut d'émargement corrigé à la main par un formateur."""
    __tablename__ = "presence_corrections"
    id: Mapped[int] = mapped_column(primary_key=True)
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id"), index=True)
    apprenant_id: Mapped[int] = mapped_column(ForeignKey("classe_apprenants.id", ondelete="CASCADE"))
    statut: Mapped[str] = mapped_column(String(20))  # present | partiel | absent
    par: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ArrierePlan(Base):
    """Image d'arrière-plan du catalogue, proposée aux participants."""
    __tablename__ = "arriere_plans"
    id: Mapped[int] = mapped_column(primary_key=True)
    nom: Mapped[str] = mapped_column(String(80))
    fichier: Mapped[str] = mapped_column(String(120))
    type: Mapped[str] = mapped_column(String(60), default="image/jpeg")
    taille: Mapped[int] = mapped_column(Integer, default=0)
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
    _add_missing_columns(_engine)
    _donner_ref_aux_classes(_engine)


def _donner_ref_aux_classes(engine) -> None:
    """Base existante : une référence aléatoire pour chaque classe et chaque salle de réunion qui n'en a pas,
    et l'index unique."""
    with engine.begin() as conn:
        for table in ("classes", "rooms"):
            for (ident,) in conn.execute(text(f"SELECT id FROM {table} WHERE ref IS NULL OR ref = ''")).all():
                conn.execute(text(f"UPDATE {table} SET ref = :r WHERE id = :i"), {"r": new_ref(), "i": ident})
            conn.execute(text(f"CREATE UNIQUE INDEX IF NOT EXISTS ix_{table}_ref ON {table} (ref)"))


def _add_missing_columns(engine) -> None:
    """Base existante : ajoute les colonnes apparues depuis sa création (create_all ne modifie pas une table)."""
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            present = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name in present:
                    continue
                ddl = f'ALTER TABLE {table.name} ADD COLUMN {col.name} {col.type.compile(engine.dialect)}'
                default = col.default.arg if col.default is not None and not callable(col.default.arg) else None
                if isinstance(default, bool):
                    ddl += f" DEFAULT {int(default)}"
                elif isinstance(default, (int, float)):
                    ddl += f" DEFAULT {default}"
                elif isinstance(default, str):
                    ddl += " DEFAULT '" + default.replace("'", "''") + "'"
                conn.execute(text(ddl))


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def log_event(db, kind: str, texte: str) -> None:
    db.add(Event(kind=kind, texte=texte[:300]))
