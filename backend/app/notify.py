"""Notifications par e-mail des salles de réunions et des classes, mises dans la file d'envoi (mailqueue.py).

Chaque appel crée un lot : sa progression se suit dans l'interface (barre d'envoi)."""

from __future__ import annotations

import logging

from . import mailer
from .affectation import apprenants_de
from .db import Room, SessionLocal
from .mailqueue import NORMAL, URGENT, Courrier, envoyer_lot

log = logging.getLogger("meet.mail")

PRIORITE = {"demarrage": URGENT, "rappel": URGENT, "annulation": URGENT}
LIBELLE = {"invitation": "Invitations", "modification": "Modification", "annulation": "Annulation",
           "rappel": "Rappel", "demarrage": "Démarrage"}


def notify_room(room_id: int, kind: str, invite_ids: list[int] | None = None,
                extra: list[tuple[str, str]] | None = None, par: int | None = None) -> int | None:
    """kind : invitation | modification | annulation | rappel | demarrage.
    invite_ids : limiter aux invités (ou apprenants) indiqués ; extra : (email, nom) hors liste (ex. invités retirés).
    Renvoie le numéro du lot créé (None si personne à prévenir)."""
    db = SessionLocal()
    try:
        room = db.get(Room, room_id)
        if not room:
            return None
        courriers: list[Courrier] = []
        if room.classe_id and room.classe:
            # session d'une classe : chaque apprenant affecté reçoit son lien (compte ou lien personnel)
            for a in apprenants_de(room):
                if invite_ids is None or a.id in invite_ids:
                    m = mailer.preparer_seance(room, a, kind)
                    if m:
                        courriers.append(Courrier(a.email, a.nom, m))
            libelle = f"{LIBELLE.get(kind, kind)} · {mailer._seance_libelle(room)} · {room.classe.nom}"
            classe_id, rid = room.classe_id, room.id
        else:
            marquer = kind in ("invitation", "modification")
            for inv in room.invites:
                if invite_ids is not None and inv.id not in invite_ids:
                    continue
                p = mailer.preparer_invitation(room, inv.email, inv.nom, kind)
                if p:
                    courriers.append(Courrier(inv.email, inv.nom, p[0], p[1], f"invite:{inv.id}" if marquer else ""))
            for email, nom in extra or []:
                p = mailer.preparer_invitation(room, email, nom, kind)
                if p:
                    courriers.append(Courrier(email, nom, p[0], p[1]))
            libelle = f"{LIBELLE.get(kind, kind)} · {room.nom}"
            classe_id, rid = None, room.id
        if not courriers:
            return None
        lot = envoyer_lot(db, libelle, courriers, classe_id=classe_id, room_id=rid, par=par,
                          priorite=PRIORITE.get(kind, NORMAL))
        db.commit()
        return lot.id
    finally:
        db.close()


def notify_classe(classe_id: int, apprenant_ids: list[int] | None = None, par: int | None = None) -> int | None:
    """Inscription à une classe : e-mail avec le lien personnel et le calendrier de ses sessions."""
    from .db import Classe
    db = SessionLocal()
    try:
        classe = db.get(Classe, classe_id)
        if not classe:
            return None
        courriers = []
        for a in classe.apprenants:
            if apprenant_ids is not None and a.id not in apprenant_ids:
                continue
            m = mailer.preparer_inscription(classe, a)
            if m:
                courriers.append(Courrier(a.email, a.nom, m, cible=f"apprenant:{a.id}"))
        if not courriers:
            return None
        lot = envoyer_lot(db, f"Inscriptions · {classe.nom}", courriers, classe_id=classe.id, par=par)
        db.commit()
        return lot.id
    finally:
        db.close()
