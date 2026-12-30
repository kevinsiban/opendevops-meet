"""Mots de passe, session (cookie signé) et contrôle des rôles."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Cookie, Depends, HTTPException, status
from sqlalchemy.orm import Session

from .config import get_settings
from .db import Classe, ClasseApprenant, Room, User, get_db

COOKIE = "meet_session"
SESSION_HOURS = 12
_N, _R, _P = 2**14, 8, 1


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(pw.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)
    return "scrypt$%s$%s" % (base64.b64encode(salt).decode(), base64.b64encode(dk).decode())


def verify_password(pw: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt_b64, dk_b64 = stored.split("$")
    dk = hashlib.scrypt(pw.encode(), salt=base64.b64decode(salt_b64), n=_N, r=_R, p=_P, dklen=32)
    return hmac.compare_digest(dk, base64.b64decode(dk_b64))


def check_password_rules(pw: str) -> None:
    if len(pw) < 10:
        raise HTTPException(400, "Le mot de passe doit contenir au moins 10 caractères.")


def make_session(user: User) -> str:
    s = get_settings()
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user.id), "iat": now, "exp": now + timedelta(hours=SESSION_HOURS)},
                      s.secret_key, algorithm="HS256")


def current_user_optional(meet_session: str | None = Cookie(default=None),
                          db: Session = Depends(get_db)) -> User | None:
    if not meet_session:
        return None
    try:
        data = jwt.decode(meet_session, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    user = db.get(User, int(data["sub"]))
    if not user or not user.actif:
        return None
    return user


def current_user(user: User | None = Depends(current_user_optional)) -> User:
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Connexion requise.")
    return user


def require_admin(user: User = Depends(current_user)) -> User:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Réservé aux administrateurs.")
    return user


def require_organizer(user: User = Depends(current_user)) -> User:
    if user.role not in ("organisateur", "admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Seuls les organisateurs et les administrateurs créent des salles de réunions.")
    return user


def require_trainer(user: User = Depends(current_user)) -> User:
    # Organisateurs et formateurs créent et animent leurs classes virtuelles (comme leurs salles de réunions).
    if user.role not in ("organisateur", "formateur", "admin"):
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Seuls les organisateurs, les formateurs et les administrateurs créent des classes.")
    return user


def is_trainer(user: User, classe: Classe) -> bool:
    """Formateur de la classe (créateur ou co-formateur) ou administrateur."""
    if user.role == "admin":
        return True
    return classe.owner_id == user.id or any(f.user_id == user.id for f in classe.formateurs)


def learner_of(user: User, classe: Classe) -> ClasseApprenant | None:
    """Inscription d'un compte Meet à la classe (par son compte ou son adresse e-mail)."""
    email = (user.email or "").lower()
    return next((a for a in classe.apprenants if a.user_id == user.id or (a.email or "").lower() == email), None)


def can_manage(user: User, room: Room) -> bool:
    """Démarrer, modifier, modérer : l'organisateur de la salle de réunion ou un administrateur.
    Session d'une classe : ses formateurs ou un administrateur."""
    if room.classe_id is not None and room.classe is not None:
        return is_trainer(user, room.classe)
    return user.role == "admin" or (user.role == "organisateur" and room.owner_id == user.id)


def is_invited(user: User, room: Room) -> bool:
    if room.classe_id is not None and room.classe is not None:
        from .affectation import suit
        a = learner_of(user, room.classe)
        return a is not None and suit(a, room)
    return any(i.user_id == user.id or i.email.lower() == user.email.lower() for i in room.invites)


def can_see(user: User, room: Room) -> bool:
    """Un organisateur ne voit que ses salles de réunions ; un membre, celles où il est invité."""
    if room.classe_id is not None and room.classe is not None:
        return is_trainer(user, room.classe) or is_invited(user, room)
    if user.role == "admin":
        return True
    if user.role == "organisateur":
        return room.owner_id == user.id
    return is_invited(user, room)
