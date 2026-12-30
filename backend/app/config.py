"""Lecture de config/meet.yaml et des secrets (variables d'environnement)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlparse

import yaml


@dataclass
class SmtpConfig:
    enabled: bool = False
    host: str = ""
    port: int = 587
    security: str = "starttls"
    username: str = ""
    from_address: str = ""
    from_name: str = "OpenDevOps Meet"
    password: str = ""  # lu dans SMTP_PASSWORD, jamais dans le fichier yaml


@dataclass
class Defaults:
    max_participants_par_salon: int = 50
    salons_simultanes: int = 10
    duree_max_heures: int = 4
    salle_attente_obligatoire: bool = True
    rappel_minutes: int = 15
    # Effets de caméra (traités dans le navigateur de chaque participant)
    effets_flou: bool = True
    effets_catalogue: bool = True
    effets_image_perso: bool = True
    flou_externes_defaut: bool = False


@dataclass
class FileEnvoiConfig:
    """File d'envoi des e-mails des classes et des salles de réunions (voir mailqueue.py)."""
    debit_par_minute: int = 20        # e-mails par minute vers le serveur SMTP (0 : sans limite)
    essais: int = 3                   # essais par e-mail avant « échec »
    delais_minutes: list[int] = field(default_factory=lambda: [2, 10, 30])  # attente avant chaque nouvel essai


MAX_RETENTION_DAYS = 7


@dataclass
class RecordingsConfig:
    conservation_jours: int = MAX_RETENTION_DAYS
    # dossier partagé avec le service d'enregistrement (vu par l'API)
    dossier: str = "/recordings"
    # même dossier, vu par le service d'enregistrement
    dossier_egress: str = "/out"


@dataclass
class Settings:
    public_url: str = "https://meet.opendevops-groupe.net"
    timezone: str = "Africa/Abidjan"
    smtp: SmtpConfig = field(default_factory=SmtpConfig)
    defaults: Defaults = field(default_factory=Defaults)
    recordings: RecordingsConfig = field(default_factory=RecordingsConfig)
    file_envoi: FileEnvoiConfig = field(default_factory=FileEnvoiConfig)
    config_path: str = ""
    # Secrets et réglages d'exécution (variables d'environnement)
    secret_key: str = ""
    livekit_url: str = "http://livekit:7880"
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    livekit_udp_port: str = "7882"
    livekit_tcp_port: str = "7881"
    data_dir: str = "data"
    database_url: str = ""
    redis_url: str = ""  # vide : file d'envoi en mémoire, dans le processus de l'API

    @property
    def secure_cookies(self) -> bool:
        return urlparse(self.public_url).scheme == "https"

    @property
    def ws_url(self) -> str:
        """Adresse de signalisation vue par le navigateur (même origine, via Caddy)."""
        u = urlparse(self.public_url)
        scheme = "wss" if u.scheme == "https" else "ws"
        return f"{scheme}://{u.netloc}"

    def link(self, path: str) -> str:
        return self.public_url.rstrip("/") + path


def _build(cls, raw: dict | None):
    raw = raw or {}
    known = {k: v for k, v in raw.items() if k in cls.__dataclass_fields__}
    return cls(**known)


def load_settings() -> Settings:
    path = os.environ.get("MEET_CONFIG", str(Path(__file__).resolve().parents[2] / "config" / "meet.yaml"))
    raw: dict = {}
    if Path(path).is_file():
        with open(path, encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    s = Settings(
        public_url=str(raw.get("public_url", Settings.public_url)).rstrip("/"),
        timezone=str(raw.get("timezone", Settings.timezone)),
        smtp=_build(SmtpConfig, raw.get("smtp")),
        defaults=_build(Defaults, raw.get("defaults")),
        recordings=_build(RecordingsConfig, raw.get("enregistrements")),
        file_envoi=_build(FileEnvoiConfig, raw.get("file_envoi")),
        config_path=path,
    )
    # un enregistrement ne peut pas rester plus de 7 jours sur le serveur
    s.recordings.conservation_jours = max(1, min(int(s.recordings.conservation_jours), MAX_RETENTION_DAYS))
    env = os.environ
    s.public_url = (env.get("MEET_PUBLIC_URL") or s.public_url).rstrip("/")
    s.smtp.password = env.get("SMTP_PASSWORD", "")
    s.secret_key = env.get("MEET_SECRET_KEY", "")
    s.livekit_url = env.get("LIVEKIT_URL", s.livekit_url)
    s.livekit_api_key = env.get("LIVEKIT_API_KEY", "")
    s.livekit_api_secret = env.get("LIVEKIT_API_SECRET", "")
    s.livekit_udp_port = env.get("LIVEKIT_UDP_PORT", s.livekit_udp_port)
    s.livekit_tcp_port = env.get("LIVEKIT_TCP_PORT", s.livekit_tcp_port)
    s.data_dir = env.get("MEET_DATA_DIR", s.data_dir)
    s.recordings.dossier = env.get("MEET_RECORDINGS_DIR", s.recordings.dossier)
    s.redis_url = env.get("MEET_REDIS_URL", "")
    s.database_url = env.get("MEET_DATABASE_URL", f"sqlite:///{Path(s.data_dir) / 'meet.db'}")
    if not s.secret_key:
        raise RuntimeError("MEET_SECRET_KEY manquant : lancez scripts/generer-secrets (voir README).")
    return s


@lru_cache
def get_settings() -> Settings:
    return load_settings()
