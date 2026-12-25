"""Commandes d'exploitation.

  python -m app.cli creer-admin --identifiant kevin.diomande --nom "Kevin Siban Diomandé" --email kevin@...
      Crée (ou remet) un compte administrateur. Le mot de passe est demandé au clavier,
      il n'apparaît ni à l'écran ni dans l'historique.
"""

from __future__ import annotations

import argparse
import getpass
import sys

from sqlalchemy import select

from .config import get_settings
from .db import SessionLocal, User, init_db, log_event
from .security import check_password_rules, hash_password


def creer_admin(args) -> int:
    init_db(get_settings().database_url)
    pw = getpass.getpass("Mot de passe (10 caractères minimum) : ")
    if pw != getpass.getpass("Confirmez le mot de passe : "):
        print("Les deux saisies diffèrent.", file=sys.stderr)
        return 1
    try:
        check_password_rules(pw)
    except Exception as e:  # HTTPException
        print(getattr(e, "detail", str(e)), file=sys.stderr)
        return 1
    db = SessionLocal()
    try:
        ident = args.identifiant.lower()
        u = db.scalar(select(User).where((User.identifiant == ident) | (User.email == args.email.lower())))
        if not u:
            u = User(identifiant=ident, email=args.email.lower(), nom=args.nom)
            db.add(u)
        u.nom, u.role, u.actif = args.nom, "admin", True
        u.password_hash = hash_password(pw)
        u.activation_token = None
        log_event(db, "compte", f"Compte administrateur prêt : {u.nom}")
        db.commit()
        print(f"Administrateur prêt : {u.identifiant}")
        return 0
    finally:
        db.close()


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("creer-admin", help="créer ou réinitialiser un administrateur")
    a.add_argument("--identifiant", required=True)
    a.add_argument("--nom", required=True)
    a.add_argument("--email", required=True)
    args = p.parse_args(argv)
    return {"creer-admin": creer_admin}[args.cmd](args)


if __name__ == "__main__":
    raise SystemExit(main())
