"""Point d'entrée de l'API OpenDevOps Meet."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import FastAPI
from sqlalchemy import select

from .common import get_runtime
from .config import get_settings
from .db import Room, SessionLocal, init_db, utcnow
from .notify import notify_room
from .routes import admin, auth, guest, recordings, rooms, webhook

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("meet")


def send_due_reminders() -> int:
    """Rappel par e-mail N minutes avant chaque réunion programmée (N : paramètres)."""
    db = SessionLocal()
    try:
        minutes = get_runtime(db)["rappel_minutes"]
        if minutes <= 0:
            return 0
        now = utcnow()
        due = db.scalars(select(Room).where(Room.annule.is_(False), Room.type == "programme",
                                            Room.rappel_envoye.is_(False), Room.debut.is_not(None),
                                            Room.debut <= now + timedelta(minutes=minutes),
                                            Room.debut > now - timedelta(minutes=5))).all()
        ids = []
        for r in due:
            r.rappel_envoye = True
            ids.append(r.id)
        db.commit()
    finally:
        db.close()
    for rid in ids:
        notify_room(rid, "rappel")
    return len(ids)


async def _reminder_loop():
    while True:
        try:
            await asyncio.to_thread(send_due_reminders)
            await asyncio.to_thread(recordings.purge_expired)
        except Exception:
            log.exception("Échec des tâches périodiques (rappels, purge des enregistrements)")
        await asyncio.sleep(60)


@asynccontextmanager
async def lifespan(app: FastAPI):
    s = get_settings()
    init_db(s.database_url)
    log.info("OpenDevOps Meet : %s (configuration %s)", s.public_url, s.config_path)
    task = asyncio.create_task(_reminder_loop())
    yield
    task.cancel()


def create_app(start_background: bool = True) -> FastAPI:
    app = FastAPI(title="OpenDevOps Meet", lifespan=lifespan if start_background else None,
                  docs_url="/api/docs", openapi_url="/api/openapi.json")
    for r in (auth.router, rooms.router, guest.router, recordings.router, admin.router, webhook.router):
        app.include_router(r)

    @app.get("/api/health")
    def health():
        return {"ok": True}

    return app


app = create_app()
