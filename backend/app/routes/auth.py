from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import User, get_db, log_event, utcnow
from ..security import (COOKIE, SESSION_HOURS, check_password_rules, current_user,
                        hash_password, make_session, verify_password)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    identifiant: str
    mot_de_passe: str


class ActivateIn(BaseModel):
    mot_de_passe: str


def user_out(u: User) -> dict:
    return {"id": u.id, "identifiant": u.identifiant, "nom": u.nom, "email": u.email, "role": u.role}


def _set_cookie(resp: Response, user: User) -> None:
    resp.set_cookie(COOKIE, make_session(user), max_age=SESSION_HOURS * 3600, httponly=True,
                    samesite="lax", secure=get_settings().secure_cookies, path="/")


@router.post("/login")
def login(data: LoginIn, resp: Response, db: Session = Depends(get_db)):
    ident = data.identifiant.strip().lower()
    user = db.scalar(select(User).where(or_(User.identifiant == ident, User.email == ident)))
    if not user or not user.actif or not verify_password(data.mot_de_passe, user.password_hash):
        raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    user.last_login = utcnow()
    db.commit()
    _set_cookie(resp, user)
    return user_out(user)


@router.post("/logout")
def logout(resp: Response):
    resp.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


@router.get("/activation/{token}")
def activation_info(token: str, db: Session = Depends(get_db)):
    user = _activation_user(db, token)
    return {"nom": user.nom, "identifiant": user.identifiant}


@router.post("/activation/{token}")
def activate(token: str, data: ActivateIn, resp: Response, db: Session = Depends(get_db)):
    user = _activation_user(db, token)
    check_password_rules(data.mot_de_passe)
    user.password_hash = hash_password(data.mot_de_passe)
    user.activation_token = None
    user.activation_expire = None
    user.last_login = utcnow()
    log_event(db, "compte", f"Compte activé : {user.nom}")
    db.commit()
    _set_cookie(resp, user)
    return user_out(user)


def _activation_user(db: Session, token: str) -> User:
    user = db.scalar(select(User).where(User.activation_token == token))
    if not user or not user.actif or (user.activation_expire and user.activation_expire < utcnow()):
        raise HTTPException(404, "Ce lien d'activation n'est plus valable. Demandez-en un nouveau à un administrateur.")
    return user
