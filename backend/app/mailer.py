"""Envoi des e-mails (invitations, modifications, annulations, rappels, activation).

Si `smtp.enabled` vaut false dans meet.yaml, chaque e-mail est enregistré dans
data/mails/ au format .eml au lieu d'être envoyé : pratique pour un essai local.
"""

from __future__ import annotations

import logging
import smtplib
import ssl
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import get_settings
from .db import Room, new_token

log = logging.getLogger("meet.mail")

MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def local(dt: datetime) -> datetime:
    utc = dt.replace(tzinfo=timezone.utc)
    try:
        return utc.astimezone(ZoneInfo(get_settings().timezone))
    except Exception:  # fuseau inconnu ou base des fuseaux absente : on garde l'heure UTC
        log.warning("Fuseau horaire %r indisponible : heures affichées en UTC", get_settings().timezone)
        return utc


def fr_date(dt: datetime) -> str:
    d = local(dt)
    suffixe = " (UTC)" if d.utcoffset() is not None and d.tzinfo is timezone.utc else ""
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} {d.year} à {d:%H:%M}{suffixe}"


def _ics(room: Room, method: str, sequence: int) -> str:
    s = get_settings()
    start = room.debut
    end = start + timedelta(minutes=room.duree_min)
    fmt = "%Y%m%dT%H%M%SZ"
    def esc(t):
        return t.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")
    lines = [
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//OpenDevOps//Meet//FR", f"METHOD:{method}",
        "BEGIN:VEVENT",
        f"UID:salon-{room.id}@{s.public_url.split('//')[-1]}",
        f"SEQUENCE:{sequence}",
        f"DTSTAMP:{datetime.now(timezone.utc):{fmt}}",
        f"DTSTART:{start:{fmt}}", f"DTEND:{end:{fmt}}",
        f"SUMMARY:{esc(room.nom)}",
        f"DESCRIPTION:{esc(room.description or '')}\\n\\nLien : {s.link('/i/' + room.invite_token)}\\nCode : {room.code_acces}",
        f"LOCATION:{s.link('/i/' + room.invite_token)}",
        f"STATUS:{'CANCELLED' if method == 'CANCEL' else 'CONFIRMED'}",
        "END:VEVENT", "END:VCALENDAR",
    ]
    return "\r\n".join(lines) + "\r\n"


def _send(to: str, subject: str, text: str, ics: tuple[str, str] | None = None) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = formataddr((s.smtp.from_name, s.smtp.from_address))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=s.smtp.from_address.split("@")[-1] or None)
    msg.set_content(text)
    if ics:
        content, method = ics
        msg.add_attachment(content.encode(), maintype="text", subtype="calendar",
                           filename="invitation.ics", params={"method": method})
    if not s.smtp.enabled:
        out = Path(s.data_dir) / "mails"
        out.mkdir(parents=True, exist_ok=True)
        name = f"{datetime.now():%Y%m%d-%H%M%S}-{new_token(4)}.eml"
        (out / name).write_bytes(bytes(msg))
        log.info("E-mail enregistré (envoi désactivé) : %s -> %s", subject, to)
        return
    ctx = ssl.create_default_context()
    if s.smtp.security == "ssl":
        server = smtplib.SMTP_SSL(s.smtp.host, s.smtp.port, context=ctx, timeout=20)
    else:
        server = smtplib.SMTP(s.smtp.host, s.smtp.port, timeout=20)
        if s.smtp.security == "starttls":
            server.starttls(context=ctx)
    with server:
        if s.smtp.username:
            server.login(s.smtp.username, s.smtp.password)
        server.send_message(msg)
    log.info("E-mail envoyé : %s -> %s", subject, to)


def send_safe(*args, **kwargs) -> bool:
    try:
        _send(*args, **kwargs)
        return True
    except Exception:  # un e-mail en échec ne doit pas bloquer la création d'un salon
        log.exception("Échec d'envoi d'e-mail")
        return False


def _details(room: Room) -> str:
    s = get_settings()
    quand = fr_date(room.debut) + f" (durée prévue : {room.duree_min} min)" if room.debut else "Salon permanent"
    return (f"Réunion : {room.nom}\n"
            f"Organisée par : {room.owner.nom}\n"
            f"Quand : {quand}\n\n"
            f"{room.description or ''}\n\n"
            f"Pour rejoindre : {s.link('/i/' + room.invite_token)}\n"
            f"Code d'accès : {room.code_acces}\n\n"
            "Vous entrerez dès que l'organisateur aura démarré la réunion.\n")


def invitation(room: Room, to: str, nom: str, kind: str = "invitation") -> bool:
    try:
        return _invitation(room, to, nom, kind)
    except Exception:  # aucune erreur de mise en forme ne doit passer sous silence
        log.exception("Échec de préparation de l'e-mail « %s » pour %s", kind, to)
        return False


def _invitation(room: Room, to: str, nom: str, kind: str) -> bool:
    titres = {"invitation": "Invitation", "modification": "Réunion modifiée",
              "annulation": "Réunion annulée", "rappel": "Rappel"}
    intro = {
        "invitation": "Vous êtes invité(e) à une réunion OpenDevOps Meet.",
        "modification": "Les informations de la réunion ont changé. Voici les nouvelles.",
        "annulation": "Cette réunion est annulée.",
        "rappel": "Votre réunion commence bientôt.",
    }[kind]
    text = f"Bonjour {nom or ''},\n\n{intro}\n\n{_details(room)}\n— OpenDevOps Meet\n"
    ics = None
    if room.debut and kind in ("invitation", "modification", "annulation"):
        method = "CANCEL" if kind == "annulation" else "REQUEST"
        ics = (_ics(room, method, {"invitation": 0, "modification": 1, "annulation": 2}[kind]), method)
    return send_safe(to, f"{titres[kind]} : {room.nom}", text, ics)


def activation(to: str, nom: str, token: str) -> bool:
    s = get_settings()
    text = (f"Bonjour {nom},\n\nUn compte OpenDevOps Meet a été créé pour vous.\n"
            f"Choisissez votre mot de passe ici (lien valable 72 heures) :\n"
            f"{s.link('/activer/' + token)}\n\n— OpenDevOps Meet\n")
    return send_safe(to, "Activez votre compte OpenDevOps Meet", text)


def test_mail(to: str) -> bool:
    return send_safe(to, "E-mail de test OpenDevOps Meet", "La configuration de messagerie fonctionne.\n")
