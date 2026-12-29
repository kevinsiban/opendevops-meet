"""Arrière-plans de caméra : catalogue d'images géré par les administrateurs.

Le flou et le remplacement de l'arrière-plan sont calculés dans le navigateur de chaque
participant : le serveur ne fait que fournir les images du catalogue et les réglages.
Les images et les réglages sont publics (un invité externe n'a pas de compte) ; ils ne
contiennent rien de confidentiel. Une image personnelle reste dans le navigateur.
"""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..common import get_runtime, iso
from ..config import get_settings
from ..db import ArrierePlan, Classe, Room, User, get_db, log_event
from ..security import require_admin

router = APIRouter(prefix="/api", tags=["arrière-plans"])
log = logging.getLogger("meet.arriere_plans")

MAX_BYTES = 5 * 1024 * 1024
TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
SIGNATURES = {".jpg": (b"\xff\xd8\xff",), ".png": (b"\x89PNG\r\n\x1a\n",), ".webp": (b"RIFF",)}
VALEURS_FIXES = ("", "flou-leger", "flou-fort")


def dossier() -> Path:
    d = Path(get_settings().data_dir) / "arriere-plans"
    d.mkdir(parents=True, exist_ok=True)
    return d


def image_url(bg: ArrierePlan) -> str:
    return f"/api/arriere-plans/{bg.id}/image"


def valider(db: Session, valeur: str | None) -> str:
    """Arrière-plan proposé par défaut pour une salle de réunion ou une classe."""
    v = (valeur or "").strip()
    if v in VALEURS_FIXES:
        return v
    if v.startswith("image:") and v[6:].isdigit() and db.get(ArrierePlan, int(v[6:])):
        return v
    raise HTTPException(400, "Arrière-plan inconnu : choisissez « aucun », un flou ou une image du catalogue.")


def reglages(db: Session) -> dict:
    rt = get_runtime(db)
    return {"flou": rt["effets_flou"], "catalogue": rt["effets_catalogue"],
            "image_perso": rt["effets_image_perso"], "flou_externes_defaut": rt["flou_externes_defaut"]}


@router.get("/arriere-plans")
def catalogue(db: Session = Depends(get_db)):
    """Réglages des effets et images du catalogue, pour l'aperçu et la réunion."""
    r = reglages(db)
    images = db.scalars(select(ArrierePlan).order_by(ArrierePlan.id)).all() if r["catalogue"] else []
    return {"reglages": r, "images": [{"id": b.id, "nom": b.nom, "valeur": f"image:{b.id}", "url": image_url(b)}
                                      for b in images]}


@router.get("/arriere-plans/{bg_id}/image")
def image(bg_id: int, db: Session = Depends(get_db)):
    bg = db.get(ArrierePlan, bg_id)
    path = dossier() / bg.fichier if bg else None
    if not bg or not path.is_file():
        raise HTTPException(404, "Image introuvable.")
    return FileResponse(path, media_type=bg.type, headers={"Cache-Control": "public, max-age=86400"})


# Administration ------------------------------------------------------------------

def _usage(db: Session, valeur: str) -> dict:
    salons = db.scalars(select(Room).where(Room.arriere_plan == valeur, Room.annule.is_(False),
                                           Room.classe_id.is_(None))).all()
    classes = db.scalars(select(Classe).where(Classe.arriere_plan == valeur, Classe.archivee.is_(False))).all()
    return {"salons": len(salons), "classes": len(classes)}


@router.get("/admin/arriere-plans")
def admin_list(_: User = Depends(require_admin), db: Session = Depends(get_db)):
    rows = db.scalars(select(ArrierePlan).order_by(ArrierePlan.id)).all()
    return [{"id": b.id, "nom": b.nom, "url": image_url(b), "taille": b.taille, "ajoute_le": iso(b.created_at),
             "utilisation": _usage(db, f"image:{b.id}")} for b in rows]


@router.post("/admin/arriere-plans", status_code=201)
async def admin_add(fichier: UploadFile, nom: str = "", admin: User = Depends(require_admin),
                    db: Session = Depends(get_db)):
    ext = TYPES.get((fichier.content_type or "").lower())
    if not ext:
        raise HTTPException(400, "Format accepté : JPG, PNG ou WebP.")
    data = await fichier.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(413, "Image trop lourde : 5 Mo au plus.")
    if not any(data.startswith(sig) for sig in SIGNATURES[ext]) or (ext == ".webp" and data[8:12] != b"WEBP"):
        raise HTTPException(400, "Le fichier n'est pas une image valide.")
    libelle = (nom or Path(fichier.filename or "image").stem).strip()[:80] or "Image"
    bg = ArrierePlan(nom=libelle, fichier="", type=fichier.content_type.lower(), taille=len(data))
    db.add(bg)
    db.flush()
    bg.fichier = f"{bg.id}{ext}"
    (dossier() / bg.fichier).write_bytes(data)
    log_event(db, "parametres", f"{admin.nom} a ajouté l'arrière-plan « {libelle} »")
    db.commit()
    return {"id": bg.id, "nom": bg.nom, "url": image_url(bg), "taille": bg.taille, "ajoute_le": iso(bg.created_at),
            "utilisation": {"salons": 0, "classes": 0}}


class RenameIn(BaseModel):
    nom: str = Field(min_length=1, max_length=80)


@router.patch("/admin/arriere-plans/{bg_id}")
def admin_rename(bg_id: int, data: RenameIn, _: User = Depends(require_admin), db: Session = Depends(get_db)):
    bg = db.get(ArrierePlan, bg_id)
    if not bg:
        raise HTTPException(404, "Image introuvable.")
    bg.nom = data.nom.strip()
    db.commit()
    return {"ok": True}


@router.delete("/admin/arriere-plans/{bg_id}")
def admin_delete(bg_id: int, admin: User = Depends(require_admin), db: Session = Depends(get_db)):
    """Retire l'image : les salles de réunions et classes qui la proposaient repassent sans arrière-plan."""
    bg = db.get(ArrierePlan, bg_id)
    if not bg:
        raise HTTPException(404, "Image introuvable.")
    valeur = f"image:{bg.id}"
    for r in db.scalars(select(Room).where(Room.arriere_plan == valeur)):
        r.arriere_plan = ""
    for c in db.scalars(select(Classe).where(Classe.arriere_plan == valeur)):
        c.arriere_plan = ""
    try:
        (dossier() / bg.fichier).unlink(missing_ok=True)
    except OSError:
        log.exception("Suppression impossible : %s", bg.fichier)
    log_event(db, "parametres", f"{admin.nom} a retiré l'arrière-plan « {bg.nom} »")
    db.delete(bg)
    db.commit()
    return {"ok": True}
