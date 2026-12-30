"""Salles de réunions : création (organisateurs et administrateurs), démarrage, participation, modération."""

from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import active_meeting, get_runtime, parse_dt, room_out, room_status
from ..config import get_settings
from ..db import (Meeting, Room, RoomInvite, User, WaitingEntry, get_db,
                  log_event, utcnow)
from ..effacement import effacer_salle
from ..livekit_client import get_livekit, make_token
from ..notify import notify_room
from .recordings import start_for, stop_for
from ..security import can_manage, can_see, current_user, is_invited, require_organizer
from . import arriere_plans

log = logging.getLogger("meet.rooms")

router = APIRouter(prefix="/api", tags=["salons"])


class InviteIn(BaseModel):
    email: EmailStr
    nom: str = ""


class RoomIn(BaseModel):
    nom: str = Field(min_length=2, max_length=160)
    description: str = ""
    type: Literal["permanent", "programme", "immediat"] = "programme"
    debut: str | None = None
    duree_min: int = Field(60, ge=5, le=24 * 60)
    salle_attente: bool = True
    micros_coupes: bool = True
    partage_ecran_tous: bool = True
    enregistrement_auto: bool = False
    max_participants: int = Field(20, ge=2, le=500)
    arriere_plan: str = ""
    invites: list[InviteIn] = []


class RoomPatch(BaseModel):
    nom: str | None = Field(None, min_length=2, max_length=160)
    description: str | None = None
    debut: str | None = None
    duree_min: int | None = Field(None, ge=5, le=24 * 60)
    salle_attente: bool | None = None
    micros_coupes: bool | None = None
    partage_ecran_tous: bool | None = None
    enregistrement_auto: bool | None = None
    max_participants: int | None = Field(None, ge=2, le=500)
    arriere_plan: str | None = None
    invites: list[InviteIn] | None = None


def room_par_ref(db: Session, ref: str) -> Room | None:
    """Salle de réunion (ou session de classe) désignée par sa référence publique."""
    return db.scalar(select(Room).where(Room.ref == ref)) if ref and len(ref) <= 32 else None


def load_room(db: Session, room_id: str) -> Room:
    room = room_par_ref(db, room_id)
    if not room or room.annule:
        raise HTTPException(404, "Salle de réunion introuvable.")
    return room


def managed_room(db: Session, room_id: str, user: User) -> Room:
    room = load_room(db, room_id)
    if not can_manage(user, room):
        # même réponse qu'une salle de réunion inexistante : un organisateur ne voit pas les salles de réunions des autres
        raise HTTPException(404, "Salle de réunion introuvable.")
    return room


def _apply_limits(db: Session, room: Room) -> None:
    rt = get_runtime(db)
    if room.max_participants > rt["max_participants_par_salon"]:
        raise HTTPException(400, f"Au plus {rt['max_participants_par_salon']} participants par salle de réunion.")
    if room.duree_min > rt["duree_max_heures"] * 60:
        raise HTTPException(400, f"Durée maximale : {rt['duree_max_heures']} heures.")
    if rt["salle_attente_obligatoire"]:
        room.salle_attente = True
    if room.type == "programme" and not room.debut:
        raise HTTPException(400, "Indiquez la date et l'heure de la réunion programmée.")


def _set_invites(db: Session, room: Room, invites: list[InviteIn]) -> tuple[list[RoomInvite], list[tuple[str, str]]]:
    """Remplace la liste ; renvoie (nouveaux invités, invités retirés)."""
    wanted = {i.email.lower(): i for i in invites}
    removed = [(i.email, i.nom) for i in room.invites if i.email.lower() not in wanted]
    room.invites = [i for i in room.invites if i.email.lower() in wanted]
    existing = {i.email.lower() for i in room.invites}
    added = []
    for email, data in wanted.items():
        if email in existing:
            continue
        member = db.scalar(select(User).where(User.email == email))
        inv = RoomInvite(email=email, nom=data.nom or (member.nom if member else ""),
                         user_id=member.id if member else None)
        room.invites.append(inv)
        added.append(inv)
    return added, removed


@router.get("/annuaire")
def directory(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Comptes actifs, pour inviter des membres (organisateurs) ou inscrire des apprenants (formateurs)."""
    if user.role not in ("organisateur", "formateur", "admin"):
        raise HTTPException(403, "Réservé aux organisateurs, formateurs et administrateurs.")
    users = db.scalars(select(User).where(User.actif.is_(True)).order_by(User.nom))
    return [{"id": u.id, "nom": u.nom, "email": u.email, "role": u.role} for u in users]


@router.get("/rooms")
def my_rooms(user: User = Depends(current_user), db: Session = Depends(get_db)):
    # les sessions des classes virtuelles sont dans « Mes classes »
    rooms = db.scalars(select(Room).where(Room.annule.is_(False), Room.classe_id.is_(None))
                       .order_by(Room.debut.is_(None), Room.debut))
    if user.role == "admin":
        # « Mes salles de réunions » d'un administrateur : les siennes et celles où il est invité ; toutes les salles de réunions sont dans l'administration
        visible = [r for r in rooms if r.owner_id == user.id or is_invited(user, r)]
    else:
        visible = [r for r in rooms if can_see(user, r)]
    out = [room_out(db, r, user) for r in visible]
    return [r for r in out if r["statut"] != "termine" or r["type"] == "permanent"]


@router.post("/rooms", status_code=201)
def create_room(data: RoomIn, tasks: BackgroundTasks, user: User = Depends(require_organizer),
                db: Session = Depends(get_db)):
    room = Room(nom=data.nom.strip(), description=data.description.strip(), type=data.type,
                debut=parse_dt(data.debut) if data.type == "programme" else None,
                duree_min=data.duree_min, owner_id=user.id, salle_attente=data.salle_attente,
                micros_coupes=data.micros_coupes, partage_ecran_tous=data.partage_ecran_tous,
                enregistrement_auto=data.enregistrement_auto, max_participants=data.max_participants,
                arriere_plan=arriere_plans.valider(db, data.arriere_plan))
    room.owner = user
    _apply_limits(db, room)
    db.add(room)
    _set_invites(db, room, data.invites)
    log_event(db, "salon", f"{user.nom} a créé la salle de réunion « {room.nom} »")
    db.commit()
    if room.invites:
        tasks.add_task(notify_room, room.id, "invitation")
    return room_out(db, room, user)


@router.get("/rooms/{room_id}")
def get_room(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    # ancien lien /salons/<numéro> ou /reunion/<numéro> : accepté pour qui voit déjà la salle de réunion,
    # qui la reçoit avec sa référence (l'interface remplace alors l'adresse) ; sinon 404 comme avant.
    if room_id.isdigit() and len(room_id) < 10:
        ancienne = db.get(Room, int(room_id))
        if ancienne and not ancienne.annule and (can_see(user, ancienne) or is_invited(user, ancienne)):
            room_id = ancienne.ref
    room = load_room(db, room_id)
    if not (can_see(user, room) or is_invited(user, room)):
        raise HTTPException(404, "Salle de réunion introuvable.")
    return room_out(db, room, user)


@router.patch("/rooms/{room_id}")
def update_room(room_id: str, data: RoomPatch, tasks: BackgroundTasks,
                user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = managed_room(db, room_id, user)
    before = (room.nom, room.debut, room.duree_min)
    for f in ("nom", "description", "duree_min", "salle_attente", "micros_coupes",
              "partage_ecran_tous", "enregistrement_auto", "max_participants"):
        v = getattr(data, f)
        if v is not None:
            setattr(room, f, v.strip() if isinstance(v, str) else v)
    if data.arriere_plan is not None:
        room.arriere_plan = arriere_plans.valider(db, data.arriere_plan)
    if data.debut is not None and room.type == "programme":
        room.debut = parse_dt(data.debut)
        room.rappel_envoye = False
    _apply_limits(db, room)
    added, removed = ([], [])
    if data.invites is not None:
        added, removed = _set_invites(db, room, data.invites)
    db.commit()
    changed = before != (room.nom, room.debut, room.duree_min)
    new_ids = [i.id for i in added]
    if changed:
        old_ids = [i.id for i in room.invites if i.id not in new_ids]
        if old_ids:
            tasks.add_task(notify_room, room.id, "modification", old_ids)
    if new_ids:
        tasks.add_task(notify_room, room.id, "invitation", new_ids)
    if removed and room.debut:
        tasks.add_task(notify_room, room.id, "annulation", [], removed)
    return room_out(db, room, user)


@router.post("/rooms/{room_id}/notify")
def resend_invitations(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Renvoie l'invitation à tous les invités (par exemple après un échec d'envoi), par la file d'envoi :
    renvoie le lot, dont la progression se suit sur /api/envois/{lot}."""
    room = managed_room(db, room_id, user)
    if not room.invites:
        raise HTTPException(400, "Cette salle de réunion n'a aucun invité.")
    lot = notify_room(room.id, "invitation", par=user.id)
    if lot is None:
        raise HTTPException(500, "Les invitations n'ont pas pu être préparées : consultez le journal de l'API (meet.mail).")
    return {"lot": lot, "total": len(room.invites)}


@router.delete("/rooms/{room_id}")
async def delete_room(room_id: str, tasks: BackgroundTasks, user: User = Depends(current_user),
                      db: Session = Depends(get_db)):
    """Supprime définitivement la salle de réunion : son organisateur ou un administrateur. Elle disparaît aussitôt
    (annulée, liens d'invitation désactivés) ; ensuite, en tâche de fond, les invités d'une réunion à venir sont
    prévenus, puis la salle est effacée avec ses réunions, présences, enregistrements et fichiers partagés
    (fichiers compris). Refusé pendant une réunion en cours. Une session de classe se supprime depuis sa classe."""
    room = managed_room(db, room_id, user)
    if room.classe_id is not None:
        raise HTTPException(400, "C'est une session de classe : supprimez-la depuis la classe.")
    if active_meeting(db, room):
        raise HTTPException(409, "Une réunion est en cours : terminez-la avant de supprimer la salle de réunion.")
    notify = bool(room.invites) and room.debut is not None and room.debut > utcnow() and not room.meetings
    room.annule = True
    log_event(db, "salon", f"{user.nom} a supprimé la salle de réunion « {room.nom} »")
    db.commit()
    tasks.add_task(_annoncer_puis_effacer, room.id, notify)
    return {"ok": True}


def _annoncer_puis_effacer(room_id: int, notify: bool) -> None:
    if notify:
        try:
            notify_room(room_id, "annulation")
        except Exception:  # noqa: BLE001 — une annonce en échec n'empêche pas la suppression
            log.exception("Annonce d'annulation de la salle de réunion %s", room_id)
    effacer_salle(room_id)


def _token_response(db: Session, room: Room, identity: str, name: str, admin: bool) -> dict:
    return {"token": make_token(room, identity, name, admin=admin),
            "url": get_settings().ws_url, "salon": room_out(db, room)}


@router.post("/rooms/{room_id}/start")
async def start_meeting(room_id: str, tasks: BackgroundTasks, user: User = Depends(current_user),
                        db: Session = Depends(get_db)):
    """Démarrer la réunion : organisateur de la salle de réunion ou administrateur uniquement.
    Les invités sont prévenus par e-mail que la réunion a commencé (sauf celui qui la démarre)."""
    room = load_room(db, room_id)
    if not can_manage(user, room):
        if can_see(user, room) or is_invited(user, room):
            raise HTTPException(403, "Seul l'organisateur ou un administrateur démarre la réunion.")
        raise HTTPException(404, "Salle de réunion introuvable.")
    if room_status(db, room) == "termine":
        raise HTTPException(409, "Cette réunion est terminée.")
    if not active_meeting(db, room):
        rt = get_runtime(db)
        running = db.scalars(select(Meeting).where(Meeting.fin.is_(None))).all()
        if len(running) >= rt["salons_simultanes"]:
            raise HTTPException(409, f"Le serveur accueille déjà {len(running)} réunions simultanées (maximum atteint).")
        await get_livekit().create_room(room)
        db.add(Meeting(room_id=room.id, demarre_par=user.id))
        log_event(db, "reunion", f"{user.nom} a démarré « {room.nom} »")
        db.commit()
        prevenir = [i.id for i in room.invites if i.email.lower() != (user.email or "").lower()]
        if prevenir:
            tasks.add_task(notify_room, room.id, "demarrage", prevenir)
        elif room.classe_id:
            tasks.add_task(notify_room, room.id, "demarrage")  # session : tous les apprenants
        if room.enregistrement_auto:
            try:
                await start_for(db, room, user)
            except HTTPException:
                pass  # la réunion démarre même si l'enregistrement échoue
    return _token_response(db, room, f"u{user.id}", user.nom, admin=True)


@router.post("/rooms/{room_id}/join")
def join_meeting(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Membre invité : rejoint une réunion déjà démarrée, sans salle d'attente."""
    room = load_room(db, room_id)
    manage = can_manage(user, room)
    if not (manage or is_invited(user, room)):
        raise HTTPException(404, "Salle de réunion introuvable.")
    if not active_meeting(db, room):
        raise HTTPException(409, "La réunion n'a pas encore commencé : l'organisateur doit la démarrer.")
    return _token_response(db, room, f"u{user.id}", user.nom, admin=manage)


@router.post("/rooms/{room_id}/end")
async def end_meeting(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = managed_room(db, room_id, user)
    m = active_meeting(db, room)
    if m:
        await stop_for(db, room)
        await get_livekit().delete_room(room)
        m.fin = utcnow()
        for p in m.presences:
            p.depart = p.depart or m.fin
        for w in db.scalars(select(WaitingEntry).where(WaitingEntry.meeting_id == m.id,
                                                       WaitingEntry.statut == "attente")):
            w.statut = "refuse"
        log_event(db, "reunion", f"Fin de la réunion « {room.nom} »")
        db.commit()
    return {"ok": True}


# Salle d'attente -------------------------------------------------------------

@router.get("/rooms/{room_id}/waiting")
def waiting_list(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = managed_room(db, room_id, user)
    m = active_meeting(db, room)
    if not m:
        return []
    rows = db.scalars(select(WaitingEntry).where(WaitingEntry.meeting_id == m.id,
                                                 WaitingEntry.statut == "attente").order_by(WaitingEntry.id))
    return [{"id": w.id, "nom": w.nom, "depuis": w.created_at.isoformat() + "Z"} for w in rows]


@router.post("/rooms/{room_id}/waiting/{entry_id}/{decision}")
def decide(room_id: str, entry_id: int, decision: Literal["admettre", "refuser"],
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = managed_room(db, room_id, user)
    w = db.get(WaitingEntry, entry_id)
    if not w or w.room_id != room.id or w.statut != "attente":
        raise HTTPException(404, "Demande introuvable.")
    w.statut = "admis" if decision == "admettre" else "refuse"
    db.commit()
    return {"ok": True}


# Modération ------------------------------------------------------------------

@router.get("/rooms/{room_id}/participants")
async def participants(room_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = managed_room(db, room_id, user)
    return await get_livekit().list_participants(room)


PAROLE = {"donner-parole": (["camera", "microphone"], "micro-camera"), "donner-micro": (["microphone"], "micro")}


@router.post("/rooms/{room_id}/participants/{identity}/{action}")
async def moderate(room_id: str, identity: str,
                   action: Literal["exclure", "couper-micro", "baisser-main", "autoriser-ecran", "retirer-ecran",
                                   "donner-parole", "donner-micro", "reprendre-parole"],
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    room = managed_room(db, room_id, user)
    lk = get_livekit()
    if action in PAROLE:
        # mode cours : la main est baissée, le participant peut publier micro (et caméra)
        sources, parole = PAROLE[action]
        await lk.set_publish(room, identity, sources, {"main": "", "parole": parole})
        return {"ok": True}
    if action == "reprendre-parole":
        await lk.set_publish(room, identity, None if room.mode_cours else _sources_libres(room), {"parole": ""})
        return {"ok": True}
    if action == "exclure":
        await lk.remove_participant(room, identity)
        log_event(db, "reunion", f"{user.nom} a exclu un participant de « {room.nom} »")
        db.commit()
        return {"ok": True}
    if action in ("autoriser-ecran", "retirer-ecran"):
        await lk.set_screen_share(room, identity, action == "autoriser-ecran")
        return {"ok": True}
    if action == "baisser-main":
        await lk.lower_hand(room, identity)
        return {"ok": True}
    return {"ok": await lk.mute_microphone(room, identity)}


def _sources_libres(room: Room) -> list[str]:
    return ["camera", "microphone"] + (["screen_share", "screen_share_audio"] if room.partage_ecran_tous else [])


class ModeCoursIn(BaseModel):
    actif: bool


@router.post("/rooms/{room_id}/mode-cours")
async def set_mode_cours(room_id: str, data: ModeCoursIn, user: User = Depends(current_user),
                         db: Session = Depends(get_db)):
    """Active ou coupe le mode cours pendant la session : les participants qui ne gèrent pas
    la réunion perdent (ou retrouvent) le droit de publier. Les formateurs gardent tous leurs droits."""
    room = managed_room(db, room_id, user)
    room.mode_cours = data.actif
    db.commit()
    if active_meeting(db, room):
        lk = get_livekit()
        for p in await lk.list_participants(room):
            if p.get("metadata") == "organisateur":
                continue
            await lk.set_publish(room, p["identity"], None if data.actif else _sources_libres(room), {"parole": ""})
    return {"mode_cours": room.mode_cours}
