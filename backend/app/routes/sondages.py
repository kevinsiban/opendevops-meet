"""Sondages pendant une session de classe (ou une réunion).

- Le formateur les prépare dans la fiche de la classe (brouillons), ou les crée pendant la session.
- Pendant la session, un animateur lance une question : chaque participant la voit et répond (une réponse,
  modifiable tant que la question est ouverte). Compte à rebours facultatif : la question se ferme seule.
- L'animateur voit les résultats en direct et décide de les montrer aux participants. Réponses nominatives
  ou anonymes (le nom n'est alors ni montré ni exporté).
- Les résultats restent dans la classe, par session ; export Excel.

Pendant la session, l'accès passe par le jeton de réunion (comme les fichiers partagés) : il identifie le
participant et la salle, et dit s'il anime (roomAdmin). Hors session, par le compte du formateur.
"""

from __future__ import annotations

import io
import json
from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import iso, seance_numero
from ..db import Classe, Room, Sondage, SondageReponse, User, get_db, utcnow
from ..livekit_client import get_livekit
from ..security import current_user, is_trainer

router = APIRouter(prefix="/api", tags=["sondages"])
TYPES = ("unique", "multiple", "texte")


class SondageIn(BaseModel):
    question: str = Field(min_length=2, max_length=300)
    type: str = "unique"
    options: list[str] = Field(default_factory=list, max_length=12)
    anonyme: bool = False
    duree_s: int | None = Field(None, ge=10, le=3600)


class ReponseIn(BaseModel):
    choix: list[int] = Field(default_factory=list, max_length=12)
    texte: str = Field("", max_length=1000)


class MontrerIn(BaseModel):
    montrer: bool


# --- Outils ------------------------------------------------------------------------------

def _valider(data: SondageIn) -> list[str]:
    if data.type not in TYPES:
        raise HTTPException(400, "Type attendu : unique, multiple ou texte.")
    options = [o.strip()[:120] for o in data.options if o.strip()]
    if data.type != "texte" and len(options) < 2:
        raise HTTPException(400, "Donnez au moins deux choix.")
    if len({o.lower() for o in options}) != len(options):
        raise HTTPException(400, "Deux choix sont identiques.")
    return options if data.type != "texte" else []


def _fermer_si_echu(db: Session, s: Sondage) -> None:
    if s.etat == "ouvert" and s.duree_s and s.ouvert_at and utcnow() >= s.ouvert_at + timedelta(seconds=s.duree_s):
        s.etat, s.ferme_at = "ferme", s.ouvert_at + timedelta(seconds=s.duree_s)
        db.commit()


def resultats(s: Sondage, *, noms: bool) -> dict:
    options = json.loads(s.options or "[]")
    compte = [0] * len(options)
    textes = []
    for r in s.reponses:
        for i in json.loads(r.choix or "[]"):
            if 0 <= i < len(compte):
                compte[i] += 1
        if r.texte:
            textes.append({"texte": r.texte, **({"nom": r.nom} if noms and not s.anonyme else {})})
    out = {"total": len(s.reponses), "compte": compte, "textes": textes}
    if noms and not s.anonyme:
        out["detail"] = [{"nom": r.nom, "choix": json.loads(r.choix or "[]"), "texte": r.texte, "le": iso(r.at)}
                         for r in s.reponses]
    return out


def sondage_out(s: Sondage, *, animateur: bool, identity: str | None = None) -> dict:
    reste = None
    if s.etat == "ouvert" and s.duree_s and s.ouvert_at:
        reste = max(0, int((s.ouvert_at + timedelta(seconds=s.duree_s) - utcnow()).total_seconds()))
    out = {"id": s.id, "question": s.question, "type": s.type, "options": json.loads(s.options or "[]"),
           "anonyme": s.anonyme, "duree_s": s.duree_s, "etat": s.etat, "montrer": s.montrer, "reste_s": reste,
           "ouvert_le": iso(s.ouvert_at), "ferme_le": iso(s.ferme_at), "nb_reponses": len(s.reponses),
           "session": ({"id": s.room.ref, "numero": seance_numero(s.room)} if s.room_id and s.room else None)}
    if identity:
        mien = next((r for r in s.reponses if r.identity == identity), None)
        out["ma_reponse"] = {"choix": json.loads(mien.choix), "texte": mien.texte} if mien else None
    if animateur or (s.montrer and s.etat != "brouillon"):
        out["resultats"] = resultats(s, noms=animateur)
    return out


# --- Pendant la session : jeton de réunion -----------------------------------------------------

def _participant(authorization: str | None, db: Session) -> tuple[Room, str, str, bool]:
    """(salle, identité, nom, anime) d'après le jeton LiveKit du participant."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Jeton de réunion manquant.")
    try:
        claims = get_livekit().verify_token(authorization.split(" ", 1)[1].strip())
    except Exception:  # noqa: BLE001 — jeton illisible, mal signé ou expiré
        raise HTTPException(401, "Jeton de réunion invalide ou expiré.") from None
    room_name = claims.video.room if claims.video else ""
    room = db.scalar(select(Room).where(Room.lk_room == room_name)) if room_name else None
    if not room or not claims.video.room_join or room.annule:
        raise HTTPException(403, "Ce jeton ne donne pas accès à cette réunion.")
    return room, claims.identity, claims.name or claims.identity, bool(claims.video.room_admin)


def _sondage_de_la_salle(db: Session, room: Room, sid: int) -> Sondage:
    s = db.get(Sondage, sid)
    if not s or not (s.room_id == room.id or (room.classe_id and s.classe_id == room.classe_id)):
        raise HTTPException(404, "Sondage introuvable.")
    return s


@router.get("/meeting-sondages")
def en_reunion(authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    """Le sondage ouvert (ou le dernier montré) ; pour un animateur, aussi la liste des sondages."""
    room, identity, _, anime = _participant(authorization, db)
    poses = db.scalars(select(Sondage).where(Sondage.room_id == room.id).order_by(Sondage.id)).all()
    for s in poses:
        _fermer_si_echu(db, s)
    actif = next((s for s in reversed(poses) if s.etat == "ouvert"), None) \
        or next((s for s in reversed(poses) if s.etat == "ferme" and s.montrer), None)
    out = {"anime": anime, "actif": sondage_out(actif, animateur=anime, identity=identity) if actif else None}
    if anime:
        brouillons = db.scalars(select(Sondage).where(Sondage.classe_id == room.classe_id, Sondage.etat == "brouillon")
                                .order_by(Sondage.id)).all() if room.classe_id else []
        brouillons += [s for s in poses if s.etat == "brouillon" and s not in brouillons]
        out["brouillons"] = [sondage_out(s, animateur=True) for s in brouillons]
        out["poses"] = [sondage_out(s, animateur=True) for s in poses if s.etat != "brouillon"]
    return out


@router.post("/meeting-sondages", status_code=201)
def creer_en_reunion(data: SondageIn, lancer: bool = False, authorization: str | None = Header(default=None),
                     db: Session = Depends(get_db)):
    room, _, nom, anime = _participant(authorization, db)
    if not anime:
        raise HTTPException(403, "Seul un animateur crée un sondage.")
    s = Sondage(classe_id=room.classe_id, room_id=room.id, question=data.question.strip(), type=data.type,
                options=json.dumps(_valider(data), ensure_ascii=False), anonyme=data.anonyme, duree_s=data.duree_s,
                cree_par=nom)
    db.add(s)
    db.flush()
    if lancer:
        _lancer(db, room, s)
    db.commit()
    return sondage_out(s, animateur=True)


def _lancer(db: Session, room: Room, s: Sondage) -> None:
    for autre in db.scalars(select(Sondage).where(Sondage.room_id == room.id, Sondage.etat == "ouvert")).all():
        autre.etat, autre.ferme_at = "ferme", utcnow()
    for autre in db.scalars(select(Sondage).where(Sondage.room_id == room.id, Sondage.montrer.is_(True))).all():
        autre.montrer = False  # un seul résultat affiché à la fois
    s.room_id, s.etat, s.ouvert_at, s.ferme_at, s.montrer = room.id, "ouvert", utcnow(), None, False


@router.post("/meeting-sondages/{sid}/{action}")
def agir_en_reunion(sid: int, action: str, data: MontrerIn | None = None, authorization: str | None = Header(default=None),
                    db: Session = Depends(get_db)):
    """lancer | fermer | montrer (montrer : true/false). Un sondage déjà posé se relance comme une copie."""
    room, _, nom, anime = _participant(authorization, db)
    if not anime:
        raise HTTPException(403, "Réservé aux animateurs.")
    s = _sondage_de_la_salle(db, room, sid)
    if action == "lancer":
        # relancer, ou lancer une question préparée dans la classe (qui reste prête pour les sessions suivantes) :
        # une nouvelle question, les réponses d'avant restent
        if s.etat != "brouillon" or s.room_id is None:
            s = Sondage(classe_id=s.classe_id, room_id=room.id, question=s.question, type=s.type, options=s.options,
                        anonyme=s.anonyme, duree_s=s.duree_s, cree_par=nom)
            db.add(s)
            db.flush()
        _lancer(db, room, s)
    elif action == "fermer":
        if s.etat == "ouvert":
            s.etat, s.ferme_at = "ferme", utcnow()
    elif action == "montrer":
        if s.etat == "brouillon":
            raise HTTPException(409, "Ce sondage n'a pas encore été posé.")
        if data and data.montrer:
            for autre in db.scalars(select(Sondage).where(Sondage.room_id == room.id, Sondage.montrer.is_(True))).all():
                autre.montrer = False
        s.montrer = bool(data and data.montrer)
    else:
        raise HTTPException(404, "Action inconnue.")
    db.commit()
    return sondage_out(s, animateur=True)


@router.put("/meeting-sondages/{sid}/reponse")
def repondre(sid: int, data: ReponseIn, authorization: str | None = Header(default=None), db: Session = Depends(get_db)):
    room, identity, nom, _ = _participant(authorization, db)
    s = db.get(Sondage, sid)
    if not s or s.room_id != room.id:
        raise HTTPException(404, "Sondage introuvable.")
    _fermer_si_echu(db, s)
    if s.etat != "ouvert":
        raise HTTPException(409, "Ce sondage est fermé.")
    n = len(json.loads(s.options or "[]"))
    choix = sorted({i for i in data.choix if 0 <= i < n})
    texte = data.texte.strip()
    if s.type == "unique" and len(choix) != 1:
        raise HTTPException(400, "Choisissez une réponse.")
    if s.type == "multiple" and not choix:
        raise HTTPException(400, "Choisissez au moins une réponse.")
    if s.type == "texte" and not texte:
        raise HTTPException(400, "Écrivez votre réponse.")
    r = db.scalar(select(SondageReponse).where(SondageReponse.sondage_id == s.id, SondageReponse.identity == identity))
    if not r:
        r = SondageReponse(sondage_id=s.id, identity=identity)
        db.add(r)
    r.nom, r.choix, r.texte, r.at = nom[:160], json.dumps(choix), texte if s.type == "texte" else "", utcnow()
    db.commit()
    db.refresh(s)
    return sondage_out(s, animateur=False, identity=identity)


# --- Dans la fiche de la classe : compte du formateur -------------------------------------------

def _classe(db: Session, ref: str, user: User) -> Classe:
    c = db.scalar(select(Classe).where(Classe.ref == ref))
    if not c or c.archivee or not is_trainer(user, c):
        raise HTTPException(404, "Classe introuvable.")
    return c


def _sondage_classe(db: Session, c: Classe, sid: int) -> Sondage:
    s = db.get(Sondage, sid)
    if not s or s.classe_id != c.id:
        raise HTTPException(404, "Sondage introuvable.")
    return s


@router.get("/classes/{classe_id}/sondages")
def liste(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _classe(db, classe_id, user)
    rows = db.scalars(select(Sondage).where(Sondage.classe_id == c.id).order_by(Sondage.id)).all()
    for s in rows:
        _fermer_si_echu(db, s)
    return {"brouillons": [sondage_out(s, animateur=True) for s in rows if s.etat == "brouillon"],
            "poses": [sondage_out(s, animateur=True) for s in reversed(rows) if s.etat != "brouillon"]}


@router.post("/classes/{classe_id}/sondages", status_code=201)
def preparer(classe_id: str, data: SondageIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _classe(db, classe_id, user)
    s = Sondage(classe_id=c.id, question=data.question.strip(), type=data.type,
                options=json.dumps(_valider(data), ensure_ascii=False), anonyme=data.anonyme, duree_s=data.duree_s,
                cree_par=user.nom)
    db.add(s)
    db.commit()
    return sondage_out(s, animateur=True)


@router.put("/classes/{classe_id}/sondages/{sid}")
def modifier(classe_id: str, sid: int, data: SondageIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _classe(db, classe_id, user)
    s = _sondage_classe(db, c, sid)
    if s.etat != "brouillon":
        raise HTTPException(409, "Ce sondage a déjà été posé : relancez-le pendant une session pour une nouvelle version.")
    s.question, s.type, s.anonyme, s.duree_s = data.question.strip(), data.type, data.anonyme, data.duree_s
    s.options = json.dumps(_valider(data), ensure_ascii=False)
    db.commit()
    return sondage_out(s, animateur=True)


@router.delete("/classes/{classe_id}/sondages/{sid}")
def supprimer(classe_id: str, sid: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    c = _classe(db, classe_id, user)
    s = _sondage_classe(db, c, sid)
    if s.etat == "ouvert":
        raise HTTPException(409, "Ce sondage est ouvert : fermez-le d'abord.")
    db.delete(s)
    db.commit()
    return {"ok": True}


@router.get("/classes/{classe_id}/sondages.xlsx")
def export(classe_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Une feuille de synthèse (une ligne par choix) et une feuille des réponses (nominatives sauf anonymat)."""
    import re

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill

    from ..mailer import local
    c = _classe(db, classe_id, user)
    rows = [s for s in db.scalars(select(Sondage).where(Sondage.classe_id == c.id).order_by(Sondage.id)).all()
            if s.etat != "brouillon"]
    wb = Workbook()
    ws = wb.active
    ws.title = "Synthèse"
    tete = Font(name="Arial", bold=True, color="FFFFFF")
    fond = PatternFill("solid", fgColor="FF6600")
    ws.append(["Session", "Posé le", "Question", "Type", "Choix", "Réponses", "Part (%)"])
    for cell in ws[1]:
        cell.font, cell.fill = tete, fond
    heure = lambda d: local(d).strftime("%d/%m/%Y %H:%M") if d else ""
    for s in rows:
        res = resultats(s, noms=True)
        session = f"Session {seance_numero(s.room)}" if s.room else ""
        lignes = list(zip(json.loads(s.options or "[]"), res["compte"])) or [("(réponse libre)", res["total"])]
        for libelle, n in lignes:
            k = ws.max_row + 1
            ws.append([session, heure(s.ouvert_at), s.question, s.type, libelle, n, None])
            ws.cell(row=k, column=7, value=f"=IF({res['total']}=0,0,F{k}/{res['total']})").number_format = "0%"
    d = wb.create_sheet("Réponses")
    d.append(["Session", "Question", "Participant", "Réponse", "Le"])
    for cell in d[1]:
        cell.font, cell.fill = tete, fond
    for s in rows:
        options = json.loads(s.options or "[]")
        session = f"Session {seance_numero(s.room)}" if s.room else ""
        for r in s.reponses:
            rep = r.texte or ", ".join(options[i] for i in json.loads(r.choix or "[]") if i < len(options))
            d.append([session, s.question, "anonyme" if s.anonyme else r.nom, rep, heure(r.at)])
    for feuille, largeurs in ((ws, [12, 17, 48, 10, 34, 10, 10]), (d, [12, 48, 26, 48, 17])):
        for i, w in enumerate(largeurs):
            feuille.column_dimensions[chr(65 + i)].width = w
        for row in feuille.iter_rows(min_row=2):
            for cell in row:
                cell.font = Font(name="Arial")
    buf = io.BytesIO()
    wb.save(buf)
    nom = re.sub(r"[^\w-]+", "-", f"sondages-{c.nom}").strip("-")
    return StreamingResponse(iter([buf.getvalue()]),
                             media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                             headers={"Content-Disposition": f'attachment; filename="{nom}.xlsx"'})
