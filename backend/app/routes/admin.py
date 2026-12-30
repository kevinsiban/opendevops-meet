"""Administration : tableau de bord, comptes, salons, historique, paramètres."""

from __future__ import annotations

import csv
import io
import os
import shutil
from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import mailer
from ..common import get_runtime, iso, room_out, set_runtime
from ..config import get_settings
from ..db import (Classe, ClasseApprenant, ClasseFormateur, Event, Meeting, PresenceCorrection, Recording,
                  Room, RoomInvite, User, get_db, log_event, new_token, utcnow)
from ..security import require_admin
from .recordings import recording_out

router = APIRouter(prefix="/api/admin", tags=["administration"])


# Tableau de bord ---------------------------------------------------------------

def _resources(data_dir: str) -> dict:
    out = {"cpu": None, "memoire": None, "disque": None}
    try:
        load1 = os.getloadavg()[0]
        out["cpu"] = min(100, round(100 * load1 / (os.cpu_count() or 1)))
    except OSError:
        pass
    try:
        info = {}
        with open("/proc/meminfo") as f:
            for line in f:
                k, v = line.split(":")
                info[k] = int(v.split()[0])
        total, avail = info["MemTotal"], info["MemAvailable"]
        out["memoire"] = {"utilise_go": round((total - avail) / 1048576, 1), "total_go": round(total / 1048576, 1)}
    except (OSError, KeyError, ValueError):
        pass
    try:
        du = shutil.disk_usage(data_dir)
        out["disque"] = {"utilise_go": round(du.used / 1e9, 1), "total_go": round(du.total / 1e9, 1)}
    except OSError:
        pass
    return out


@router.get("/dashboard")
def dashboard(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = get_settings()
    now = utcnow()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    running = db.scalars(select(Meeting).where(Meeting.fin.is_(None))).all()
    live = []
    for m in running:
        present = [p for p in m.presences if not p.depart]
        live.append({"room_id": m.room.ref, "nom": m.room.nom, "organisateur": m.room.owner.nom,
                     "presents": len(present), "max": m.room.max_participants,
                     "depuis": iso(m.debut), "invites_presents": len([p for p in present if p.identity.startswith("invite-")])})
    meetings_month = db.scalars(select(Meeting).where(Meeting.debut >= month_start)).all()
    minutes = sum((((m.fin or now) - m.debut).total_seconds() / 60) for m in meetings_month)
    events = db.scalars(select(Event).order_by(Event.id.desc()).limit(8))
    return {
        "salons_en_cours": len(running),
        "salons_actifs": db.scalar(select(func.count(Room.id)).where(Room.annule.is_(False))),
        "participants_connectes": sum(r["presents"] for r in live),
        "invites_connectes": sum(r["invites_presents"] for r in live),
        "heures_mois": round(minutes / 60, 1),
        "reunions_mois": len(meetings_month),
        "en_cours": live,
        "ressources": _resources(s.data_dir),
        "enregistrements": _recordings_usage(db, s.recordings.dossier),
        "activite": [{"at": iso(e.at), "kind": e.kind, "texte": e.texte} for e in events],
    }


# Comptes -----------------------------------------------------------------------

class UserIn(BaseModel):
    nom: str = Field(min_length=2, max_length=120)
    identifiant: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9._-]+$")
    email: EmailStr
    role: Literal["membre", "organisateur", "formateur", "admin"] = "membre"


class UserPatch(BaseModel):
    nom: str | None = None
    role: Literal["membre", "organisateur", "formateur", "admin"] | None = None
    actif: bool | None = None


def user_row(u: User) -> dict:
    return {"id": u.id, "nom": u.nom, "identifiant": u.identifiant, "email": u.email, "role": u.role,
            "statut": u.statut, "derniere_connexion": iso(u.last_login)}


def _send_activation(u: User, tasks: BackgroundTasks) -> None:
    u.activation_token = new_token()
    u.activation_expire = utcnow() + timedelta(hours=72)
    tasks.add_task(mailer.activation, u.email, u.nom, u.activation_token, u.identifiant, u.role)


@router.get("/users")
def list_users(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    return [user_row(u) for u in db.scalars(select(User).order_by(User.nom))]


@router.post("/users", status_code=201)
def create_user(data: UserIn, tasks: BackgroundTasks, admin: User = Depends(require_admin),
                db: Session = Depends(get_db)):
    email = data.email.lower()
    if db.scalar(select(User).where((User.identifiant == data.identifiant) | (User.email == email))):
        raise HTTPException(409, "Cet identifiant ou cette adresse e-mail existe déjà.")
    u = User(nom=data.nom.strip(), identifiant=data.identifiant, email=email, role=data.role)
    _send_activation(u, tasks)
    db.add(u)
    log_event(db, "compte", f"Nouveau compte créé : {u.nom} ({u.role})")
    db.commit()
    return user_row(u)


@router.patch("/users/{user_id}")
def update_user(user_id: int, data: UserPatch, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Compte introuvable.")
    if u.id == admin.id and (data.role not in (None, "admin") or data.actif is False):
        raise HTTPException(400, "Vous ne pouvez pas retirer vos propres droits d'administrateur.")
    if data.nom:
        u.nom = data.nom.strip()
    if data.role:
        u.role = data.role
    if data.actif is not None:
        u.actif = data.actif
    db.commit()
    return user_row(u)


@router.delete("/users/{user_id}")
def delete_user(user_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Supprime définitivement un compte. Rien n'est perdu pour les autres :
    - ses salles de réunions et ses classes virtuelles passent à l'administrateur qui supprime (réunions,
      enregistrements, apprenants et émargement conservés) ;
    - ses inscriptions comme apprenant restent valables par son adresse e-mail (lien personnel) ;
    - il est retiré des classes qu'il co-anime ; l'historique garde les noms, sans lien vers le compte.
    Interdit sur son propre compte ; filet de sécurité : jamais le dernier administrateur actif."""
    u = db.get(User, user_id)
    if not u:
        raise HTTPException(404, "Compte introuvable.")
    if u.id == admin.id:
        raise HTTPException(400, "Vous ne pouvez pas supprimer votre propre compte.")
    if u.role == "admin" and not db.scalar(select(func.count(User.id)).where(
            User.role == "admin", User.actif.is_(True), User.id != u.id)):
        raise HTTPException(400, "C'est le dernier administrateur actif : nommez-en un autre avant de le supprimer.")
    salles = db.scalars(select(Room).where(Room.owner_id == u.id, Room.classe_id.is_(None))).all()
    classes = db.scalars(select(Classe).where(Classe.owner_id == u.id)).all()
    for r in db.scalars(select(Room).where(Room.owner_id == u.id)).all():   # salles et sessions
        r.owner_id = admin.id
    for c in classes:
        c.owner_id = admin.id
        # l'administrateur qui reprend la classe ne figure pas deux fois parmi les formateurs
        for f in [f for f in c.formateurs if f.user_id == admin.id]:
            db.delete(f)
    for f in db.scalars(select(ClasseFormateur).where(ClasseFormateur.user_id == u.id)).all():
        db.delete(f)
    for a in db.scalars(select(ClasseApprenant).where(ClasseApprenant.user_id == u.id)).all():
        a.nom, a.email, a.user_id = a.nom or u.nom, a.email or u.email, None
    for inv in db.scalars(select(RoomInvite).where(RoomInvite.user_id == u.id)).all():
        inv.nom, inv.user_id = inv.nom or u.nom, None
    for m in db.scalars(select(Meeting).where(Meeting.demarre_par == u.id)).all():
        m.demarre_par = None
    for rec in db.scalars(select(Recording).where(Recording.demarre_par == u.id)).all():
        rec.demarre_par = None
    for pc in db.scalars(select(PresenceCorrection).where(PresenceCorrection.par == u.id)).all():
        pc.par = None
    db.flush()
    nom, email = u.nom, u.email
    db.delete(u)
    log_event(db, "compte", f"{admin.nom} a supprimé le compte {nom} ({email}) : "
                            f"{len(salles)} salle(s) de réunions et {len(classes)} classe(s) reprises")
    db.commit()
    return {"ok": True, "salles_reprises": len(salles), "classes_reprises": len(classes)}


@router.post("/users/{user_id}/activation")
def resend_activation(user_id: int, tasks: BackgroundTasks, _: User = Depends(require_admin),
                      db: Session = Depends(get_db)):
    """Renvoie un lien pour choisir (ou réinitialiser) le mot de passe."""
    u = db.get(User, user_id)
    if not u or not u.actif:
        raise HTTPException(404, "Compte introuvable.")
    _send_activation(u, tasks)
    db.commit()
    return {"ok": True}


# Salons (tous) -------------------------------------------------------------------

@router.get("/rooms")
def all_rooms(admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    rooms = db.scalars(select(Room).where(Room.annule.is_(False), Room.classe_id.is_(None)).order_by(Room.id.desc()))
    return [room_out(db, r, admin) for r in rooms]


# Historique ----------------------------------------------------------------------

def _meeting_row(m: Meeting, db: Session | None = None) -> dict:
    end = m.fin or utcnow()
    recs = []
    if db is not None:
        recs = [recording_out(r) for r in db.scalars(select(Recording).where(Recording.meeting_id == m.id).order_by(Recording.id))]
    return {"enregistrements": recs, "id": m.id, "salon": m.room.nom, "room_id": m.room.ref, "organisateur": m.room.owner.nom,
            "debut": iso(m.debut), "fin": iso(m.fin), "duree_min": round((end - m.debut).total_seconds() / 60),
            "presents": len({p.identity for p in m.presences}), "en_cours": m.fin is None}


@router.get("/history")
def history(room_id: str | None = None, mois: str | None = None,
            _: User = Depends(require_admin), db: Session = Depends(get_db)):
    q = select(Meeting).order_by(Meeting.debut.desc())
    if room_id:  # référence publique de la salle de réunion
        q = q.join(Room, Room.id == Meeting.room_id).where(Room.ref == room_id)
    rows = db.scalars(q.limit(500)).all()
    if mois:  # AAAA-MM
        rows = [m for m in rows if m.debut.strftime("%Y-%m") == mois]
    return [_meeting_row(m, db) for m in rows]


@router.get("/history/{meeting_id}")
def history_detail(meeting_id: int, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    m = db.get(Meeting, meeting_id)
    if not m:
        raise HTTPException(404, "Réunion introuvable.")
    now = utcnow()
    pres = [{"nom": p.nom, "invite": p.identity.startswith("invite-"), "arrivee": iso(p.arrivee), "depart": iso(p.depart),
             "duree_min": round(((p.depart or now) - p.arrivee).total_seconds() / 60)}
            for p in sorted(m.presences, key=lambda a: a.arrivee)]
    return {**_meeting_row(m, db), "presences": pres}


@router.get("/history.csv")
def history_csv(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Début (UTC)", "Fin (UTC)", "Salle de réunion", "Organisateur", "Durée (min)", "Présents"])
    for m in db.scalars(select(Meeting).order_by(Meeting.debut.desc())):
        r = _meeting_row(m)
        w.writerow([r["debut"], r["fin"] or "", r["salon"], r["organisateur"], r["duree_min"], r["presents"]])
    data = "\ufeff" + buf.getvalue()  # BOM : accents corrects dans Excel
    return StreamingResponse(iter([data]), media_type="text/csv; charset=utf-8",
                             headers={"Content-Disposition": 'attachment; filename="historique-reunions.csv"'})


# Paramètres -------------------------------------------------------------------

class RuntimeIn(BaseModel):
    max_participants_par_salon: int | None = Field(None, ge=2, le=500)
    salons_simultanes: int | None = Field(None, ge=1, le=200)
    duree_max_heures: int | None = Field(None, ge=1, le=24)
    salle_attente_obligatoire: bool | None = None
    rappel_minutes: int | None = Field(None, ge=0, le=1440)
    effets_flou: bool | None = None
    effets_catalogue: bool | None = None
    effets_image_perso: bool | None = None
    flou_externes_defaut: bool | None = None


def _mask(v: str) -> str:
    return (v[:3] + "•" * 10) if v else "(non défini)"


@router.get("/settings")
def get_settings_view(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    s = get_settings()
    return {
        "fichier": s.config_path,
        "public_url": s.public_url,
        "signalisation": s.ws_url,
        "livekit": {"cle_api": _mask(s.livekit_api_key), "port_udp": s.livekit_udp_port, "port_tcp": s.livekit_tcp_port},
        "smtp": {"actif": s.smtp.enabled, "serveur": f"{s.smtp.host}:{s.smtp.port}", "securite": s.smtp.security,
                 "compte": s.smtp.username, "expediteur": s.smtp.from_address,
                 "mot_de_passe_defini": bool(s.smtp.password)},
        "reglages": get_runtime(db),
        "enregistrements": {"conservation_jours": s.recordings.conservation_jours,
                            "dossier": s.recordings.dossier, **_recordings_usage(db, s.recordings.dossier)},
    }


def _recordings_usage(db: Session, folder: str) -> dict:
    rows = db.scalars(select(Recording).where(Recording.statut == "termine")).all()
    try:
        du = shutil.disk_usage(folder)
        libre = round(du.free / 1e9, 1)
    except OSError:
        libre = None
    return {"nombre": len(rows), "taille_go": round(sum(r.taille for r in rows) / 1e9, 2), "libre_go": libre}


@router.put("/settings")
def put_settings(data: RuntimeIn, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    set_runtime(db, data.model_dump())
    log_event(db, "parametres", f"{admin.nom} a modifié les paramètres")
    db.commit()
    return get_runtime(db)


@router.post("/settings/test-email")
def send_test_email(admin: User = Depends(require_admin)):
    if not mailer.test_mail(admin.email):
        raise HTTPException(502, "L'envoi a échoué : vérifiez la section smtp de meet.yaml et SMTP_PASSWORD.")
    s = get_settings()
    where = "dans data/mails (envoi désactivé)" if not s.smtp.enabled else f"à {admin.email}"
    return {"ok": True, "message": f"E-mail de test envoyé {where}."}
