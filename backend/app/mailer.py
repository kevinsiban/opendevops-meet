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
from . import email_templates as T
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


LOGO = Path(__file__).resolve().parent / "assets" / "logo-email.png"


def _send(to: str, subject: str, text: str, ics: tuple[str, str] | None = None, html: str | None = None) -> None:
    s = get_settings()
    msg = EmailMessage()
    msg["From"] = formataddr((s.smtp.from_name, s.smtp.from_address))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=s.smtp.from_address.split("@")[-1] or None)
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
        if LOGO.is_file():  # logo intégré à l'e-mail (cid:logo) : affiché sans charger d'image externe
            msg.get_payload()[-1].add_related(LOGO.read_bytes(), maintype="image", subtype="png",
                                              cid="<logo>", filename="opendevops.png")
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
    except Exception:  # un e-mail en échec ne doit pas bloquer la création d'une salle de réunion
        log.exception("Échec d'envoi d'e-mail")
        return False


def send_email(to: str, m: T.Email, ics: tuple[str, str] | None = None) -> bool:
    return send_safe(to, m.sujet, T.text(m), ics, html=T.html(m))


# --- Dates ------------------------------------------------------------------------

def _zone_label(d: datetime) -> str:
    if d.tzinfo is timezone.utc:
        return "UTC"
    ville = get_settings().timezone.split("/")[-1].replace("_", " ")
    return f"heure d’{ville}" if ville[:1].lower() in "aeiouyh" else f"heure de {ville}"


def jour_fr(dt: datetime) -> str:
    d = local(dt)
    return f"{JOURS[d.weekday()].capitalize()} {d.day} {MOIS[d.month - 1]} {d.year}"


def heures_fr(room: Room) -> str:
    d, f = local(room.debut), local(room.debut + timedelta(minutes=room.duree_min))
    return f"{d:%H:%M} – {f:%H:%M} ({_zone_label(d)})"


def court_fr(dt: datetime) -> str:
    d = local(dt)
    return f"{JOURS[d.weekday()]} {d.day} {MOIS[d.month - 1]} à {d:%H:%M}"


# --- Réunions ----------------------------------------------------------------------

def _quand(room: Room) -> list[tuple[str, str]]:
    if room.debut:
        return [("Date", jour_fr(room.debut)), ("Heure", heures_fr(room))]
    if room.type == "immediat":
        return [("Type", "Réunion immédiate")]
    return [("Type", "Salle de réunion permanente")]


def build_room_email(room: Room, nom: str, kind: str, rappel_minutes: int | None = None) -> T.Email:
    s = get_settings()
    lien = s.link("/i/" + room.invite_token)
    orga = room.owner.nom
    desc = [("Ordre du jour", room.description)] if room.description else []
    rejoindre = T.Bouton("Rejoindre la réunion", lien)
    entree = "Vous entrerez dès que l’organisateur aura démarré la réunion et vous aura admis."
    agenda = "Le fichier d’agenda joint ajoute la réunion à votre calendrier (Outlook, Google Agenda, Apple Calendrier)."
    raison = f"Vous recevez cet e-mail parce que {orga} vous a invité(e) à cette réunion."
    quand_sujet = f", {court_fr(room.debut)}" if room.debut else ""

    if kind == "annulation":
        prevue = f"{jour_fr(room.debut)} · {heures_fr(room)}" if room.debut else "—"
        return T.Email(
            sujet=f"Réunion annulée : {room.nom}{quand_sujet}", sur_titre="Réunion annulée", titre=room.nom,
            salutation=T.salutation(nom),
            intro="L’organisateur a annulé cette réunion. Le lien et le code d’accès ne sont plus valables.",
            lignes=[("Date prévue", prevue), ("Organisateur", orga)], barrer_valeurs=bool(room.debut),
            notes=["Le fichier joint retire automatiquement la réunion de votre calendrier."] if room.debut else [],
            raison="Vous recevez cet e-mail parce que vous étiez invité(e) à cette réunion.",
            accent=T.ROUGE, couleur_sur_titre=T.ROUGE)
    if kind == "rappel":
        reste = max(0, round((room.debut - utcnow_naive()).total_seconds() / 60)) if room.debut else 0
        titre = f"Votre réunion commence dans {reste} minutes" if reste > 1 else "Votre réunion commence maintenant"
        d = local(room.debut)
        return T.Email(
            sujet=f"Rappel : {room.nom} commence dans {reste} minutes" if reste > 1 else f"Rappel : {room.nom} commence maintenant",
            sur_titre="Rappel", titre=titre, salutation=T.salutation(nom),
            intro=f"La réunion « {room.nom} » commence bientôt. Préparez votre micro et votre caméra.",
            lignes=[("Début", f"{jour_fr(room.debut)} à {d:%H:%M} ({_zone_label(d)})"), ("Organisateur", orga)],
            code=room.code_acces, bouton=T.Bouton("Rejoindre la réunion", lien, T.VERT, "#FFFFFF"), lien_secours=lien,
            raison="Vous recevez ce rappel parce que vous êtes invité(e) à cette réunion.",
            accent=T.VERT, couleur_sur_titre="#3F6B1F")
    if kind == "demarrage":
        return T.Email(
            sujet=f"La réunion a commencé : {room.nom}", sur_titre="Réunion en cours",
            titre="La réunion a commencé", salutation=T.salutation(nom),
            intro=f"{orga} vient de démarrer la réunion « {room.nom} ». Vous pouvez la rejoindre dès maintenant.",
            lignes=[("Réunion", room.nom), ("Organisateur", orga)] + desc,
            code=room.code_acces, bouton=T.Bouton("Rejoindre maintenant", lien, T.VERT, "#FFFFFF"), lien_secours=lien,
            notes=["Avec un compte OpenDevOps Meet invité à cette réunion, vous entrez directement. "
                   "Sans compte, saisissez le code d’accès : l’organisateur vous admet depuis la salle d’attente."],
            raison=raison, accent=T.VERT, couleur_sur_titre="#3F6B1F")
    modif = kind == "modification"
    return T.Email(
        sujet=f"{'Réunion modifiée' if modif else 'Invitation'} : {room.nom}{quand_sujet}",
        sur_titre="Réunion modifiée" if modif else "Invitation", titre=room.nom, salutation=T.salutation(nom),
        intro=("Les informations de la réunion ont changé. Voici les nouvelles." if modif
               else f"{orga} vous invite à une réunion en visioconférence sur OpenDevOps Meet."),
        lignes=_quand(room) + [("Organisateur", orga)] + desc,
        code=room.code_acces, bouton=rejoindre, lien_secours=lien,
        notes=([("Votre calendrier sera mis à jour avec le fichier joint." if modif else agenda)] if room.debut else [])
        + ([] if room.debut else ["La réunion commence dès que l’organisateur la démarre."]) + [entree],
        raison=raison)


def utcnow_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def preparer_invitation(room: Room, to: str, nom: str, kind: str = "invitation"):
    """E-mail d'une salle de réunion et son fichier d'agenda : (Email, ics) ou None si la mise en forme échoue."""
    try:
        m = build_room_email(room, nom, kind)
        ics = None
        if room.debut and kind in ("invitation", "modification", "annulation"):
            method = "CANCEL" if kind == "annulation" else "REQUEST"
            ics = (_ics(room, method, {"invitation": 0, "modification": 1, "annulation": 2}[kind]), method)
        return m, ics
    except Exception:  # aucune erreur de mise en forme ne doit passer sous silence
        log.exception("Échec de préparation de l'e-mail « %s » pour %s", kind, to)
        return None


def invitation(room: Room, to: str, nom: str, kind: str = "invitation") -> bool:
    p = preparer_invitation(room, to, nom, kind)
    return send_email(to, p[0], p[1]) if p else False


# --- Classes virtuelles -------------------------------------------------------------

def lien_apprenant(a) -> str:
    """Lien personnel de l'apprenant (sans compte Meet) : sa classe, ses sessions, ses rediffusions.
    Pour entrer dans une session, le code d'accès de la session, ou l'accord du formateur."""
    return get_settings().link("/c/" + a.token)


PERSO = ("Ce lien vous est personnel : il sert à compter votre présence. Ne le partagez pas. Pour entrer dans "
         "une session, saisissez son code d’accès ; sans le code, demandez l’accès : le formateur vous fera entrer.")


def _seance_libelle(room: Room) -> str:
    from .common import seance_numero
    n = seance_numero(room)
    return f"Session {n}" + (f" · {room.description}" if room.description else "") if n else (room.description or room.nom)


def build_seance_email(room: Room, a, kind: str) -> T.Email:
    classe = room.classe
    lien = lien_apprenant(a)
    formateur = classe.owner.nom
    libelle = _seance_libelle(room)
    raison = f"Vous recevez cet e-mail parce que vous êtes inscrit(e) à la classe « {classe.nom} »."
    perso = [PERSO]
    if kind == "demarrage":
        return T.Email(
            sujet=f"La session a commencé : {classe.nom}", sur_titre="Session en cours", titre="La session a commencé",
            salutation=T.salutation(a.nom),
            intro=f"{formateur} vient de démarrer la session « {libelle} ». Vous pouvez la rejoindre dès maintenant.",
            lignes=[("Classe", classe.nom), ("Session", libelle)], code=room.code_acces,
            bouton=T.Bouton("Rejoindre la session", lien, T.VERT, "#FFFFFF"), lien_secours=lien,
            notes=perso, raison=raison, accent=T.VERT, couleur_sur_titre="#3F6B1F")
    if kind == "annulation":
        return T.Email(
            sujet=f"Session annulée : {classe.nom}", sur_titre="Session annulée", titre=libelle,
            salutation=T.salutation(a.nom), intro="Cette session de la classe est annulée.",
            lignes=[("Classe", classe.nom)] + ([("Date prévue", f"{jour_fr(room.debut)} · {heures_fr(room)}")] if room.debut else []),
            raison=raison, accent=T.ROUGE, couleur_sur_titre=T.ROUGE)
    titre = "Votre session commence bientôt" if kind == "rappel" else libelle
    return T.Email(
        sujet=(f"Rappel : {classe.nom}, {libelle}" if kind == "rappel" else f"Session modifiée : {classe.nom}"),
        sur_titre="Rappel" if kind == "rappel" else "Session modifiée", titre=titre, salutation=T.salutation(a.nom),
        intro=f"Session « {libelle} » de la classe « {classe.nom} ».",
        lignes=_quand(room) + [("Formateur", formateur)], code=room.code_acces,
        bouton=T.Bouton("Rejoindre la session", lien), lien_secours=lien,
        notes=["Le bouton s’active quand le formateur démarre la session."] + perso, raison=raison)


def preparer_seance(room: Room, a, kind: str) -> T.Email | None:
    try:
        return build_seance_email(room, a, kind)
    except Exception:
        log.exception("Échec de préparation de l'e-mail de session « %s » pour %s", kind, a.email)
        return None


def seance(room: Room, a, kind: str) -> bool:
    m = preparer_seance(room, a, kind)
    return send_email(a.email, m) if m else False


def _liste_sessions(rooms: list[Room]) -> list[tuple[str, str]]:
    """(Session, date · code d'accès) : le code permet d'entrer sans attendre le formateur."""
    return [(_seance_libelle(r), (f"{jour_fr(r.debut)} · {heures_fr(r)}" if r.debut else "date à venir")
             + f" · code {r.code_acces}") for r in rooms]


def build_affectation_email(classe, a) -> T.Email | None:
    """Vos sessions de la classe (après un changement d'affectation), avec la liste d'attente."""
    from .affectation import ATTENTE, sessions_actives, statut
    try:
        lien = lien_apprenant(a)
        miennes = [r for r in sessions_actives(classe) if statut(a, r) and not r.meetings]
        affectees = [r for r in miennes if statut(a, r) != ATTENTE]
        attente = [r for r in miennes if statut(a, r) == ATTENTE]
        lignes = [("Classe", classe.nom)] + _liste_sessions(affectees)
        notes = []
        if attente:
            notes.append("Liste d’attente : " + " ; ".join(f"{x} ({y})" for x, y in _liste_sessions(attente))
                         + ". Vous serez prévenu(e) si une place se libère.")
        if not affectees:
            notes.insert(0, "Aucune session à venir ne vous est affectée pour le moment.")
        notes.append(PERSO)
        return T.Email(
            sujet=f"Vos sessions : {classe.nom}", sur_titre="Classe virtuelle", titre="Vos sessions",
            salutation=T.salutation(a.nom),
            intro=f"Voici les sessions de la classe « {classe.nom} » auxquelles vous êtes affecté(e).",
            lignes=lignes, bouton=T.Bouton("Ouvrir ma classe", lien), lien_secours=lien, notes=notes,
            raison=f"Vous recevez cet e-mail parce que vous êtes inscrit(e) à la classe « {classe.nom} ».")
    except Exception:
        log.exception("Échec de préparation de l'e-mail d'affectation pour %s", a.email)
        return None


def preparer_inscription(classe, a) -> T.Email | None:
    from .affectation import sessions_de
    try:
        lien = lien_apprenant(a)
        seances = [r for r in sessions_de(a) if r.debut]
        lignes = [("Classe", classe.nom), ("Formateur", classe.owner.nom)]
        a_venir = [r for r in seances if not r.meetings]
        lignes += _liste_sessions(a_venir[:12])
        if len(a_venir) > 12:
            lignes.append(("Et aussi", f"{len(a_venir) - 12} autres sessions, sur votre page"))
        notes = ["Les sessions sont enregistrées : chaque rediffusion se télécharge pendant "
                 f"{get_settings().recordings.conservation_jours} jours depuis ce lien."] if classe.enregistrement_auto else []
        notes.append(PERSO)
        m = T.Email(
            sujet=f"Inscription : {classe.nom}", sur_titre="Classe virtuelle", titre=classe.nom,
            salutation=T.salutation(a.nom),
            intro=f"{classe.owner.nom} vous a inscrit(e) à cette classe virtuelle sur OpenDevOps Meet."
            + (f" {classe.description}" if classe.description else ""),
            lignes=lignes, bouton=T.Bouton("Ouvrir ma classe", lien), lien_secours=lien, notes=notes,
            raison="Vous recevez cet e-mail parce qu’un formateur vous a inscrit(e) à une classe.")
        return m
    except Exception:
        log.exception("Échec de préparation de l'e-mail d'inscription pour %s", a.email)
        return None


def inscription_classe(classe, a) -> bool:
    m = preparer_inscription(classe, a)
    return send_email(a.email, m) if m else False


# --- Comptes -----------------------------------------------------------------------

ROLES = {
    "membre": "Membre : rejoint les réunions auxquelles il est invité",
    "organisateur": "Organisateur : crée ses salles de réunions et ses classes virtuelles, démarre ses réunions et ses sessions, invite",
    "formateur": "Formateur : crée ses classes virtuelles, anime les sessions, suit l’assiduité",
    "admin": "Administrateur : gère les salles de réunions, les comptes et les paramètres",
}


def activation(to: str, nom: str, token: str, identifiant: str = "", role: str = "") -> bool:
    s = get_settings()
    lignes = [("Identifiant", identifiant)] if identifiant else []
    if role in ROLES:
        lignes.append(("Rôle", ROLES[role]))
    m = T.Email(
        sujet="Activez votre compte OpenDevOps Meet", sur_titre="Bienvenue",
        titre="Votre compte OpenDevOps Meet est prêt", salutation=T.salutation(nom),
        intro="Un administrateur a créé votre compte. Choisissez votre mot de passe pour l’activer.",
        lignes=lignes, bouton=T.Bouton("Choisir mon mot de passe", s.link("/activer/" + token)),
        lien_secours=s.link("/activer/" + token),
        notes=["Ce lien est valable 72 heures. Passé ce délai, demandez-en un nouveau à un administrateur."],
        raison="Vous recevez cet e-mail parce qu’un compte a été créé à votre adresse. Si vous n’êtes pas concerné(e), ignorez-le.")
    return send_email(to, m)


def test_mail(to: str) -> bool:
    m = T.Email(sujet="E-mail de test OpenDevOps Meet", sur_titre="Test", titre="La messagerie fonctionne",
                salutation="Bonjour,", intro="Cet e-mail de test confirme que la configuration d’envoi d’OpenDevOps Meet est correcte.",
                raison="Vous recevez cet e-mail parce qu’un administrateur a lancé un test depuis les paramètres.")
    return send_email(to, m)
