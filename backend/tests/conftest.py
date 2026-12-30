import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


class FakeLiveKit:
    """Remplace le serveur LiveKit : garde la trace des appels."""

    def __init__(self):
        self.created, self.deleted, self.removed, self.muted = [], [], [], []
        self.recording, self.stopped = [], []

    async def start_recording(self, room):
        self.recording.append(room.lk_room)
        return f"EG_{len(self.recording)}"

    async def stop_recording(self, egress_id):
        self.stopped.append(egress_id)

    async def create_room(self, room):
        self.created.append(room.lk_room)

    async def delete_room(self, room):
        self.deleted.append(room.lk_room)

    async def list_participants(self, room):
        return []

    async def active_rooms(self):
        return {}

    async def remove_participant(self, room, identity):
        self.removed.append(identity)

    async def mute_microphone(self, room, identity):
        self.muted.append(identity)
        return True

    async def set_screen_share(self, room, identity, allow):
        self.muted.append(f"ecran:{identity}:{allow}")

    async def set_publish(self, room, identity, sources, attributes=None):
        self.muted.append(f"publier:{identity}:{','.join(sources) if sources else '-'}:{(attributes or {}).get('parole', '')}")

    async def lower_hand(self, room, identity):
        self.muted.append(f"main:{identity}")

    def verify_token(self, token):
        from app.livekit_client import LiveKit
        return LiveKit().verify_token(token)

    def verify_webhook(self, body, auth):
        from app.livekit_client import LiveKit
        return LiveKit().verify_webhook(body, auth)


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("MEET_SECRET_KEY", "cle-de-test-uniquement-pour-pytest-0123456789")
    monkeypatch.setenv("MEET_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("MEET_RECORDINGS_DIR", str(tmp_path / "recordings"))
    (tmp_path / "recordings").mkdir()
    monkeypatch.setenv("MEET_CONFIG", str(ROOT.parent / "config" / "meet.local.yaml"))
    monkeypatch.setenv("LIVEKIT_API_KEY", "APItest")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "secret-de-test-livekit-0123456789abcdef")
    from app import config, livekit_client
    config.get_settings.cache_clear()
    fake = FakeLiveKit()
    monkeypatch.setattr(livekit_client, "_client", fake)
    from app.routes import guest
    guest._tries.clear()
    from app import mailqueue
    mailqueue.reinitialiser()
    monkeypatch.setattr(mailqueue, "INLINE", True)  # la file envoie chaque e-mail dès sa publication
    yield tmp_path, fake
    mailqueue.reinitialiser()
    config.get_settings.cache_clear()


@pytest.fixture()
def app_ctx(env):
    from fastapi.testclient import TestClient

    from app.config import get_settings
    from app.db import SessionLocal, User, init_db
    from app.main import create_app
    from app.security import hash_password

    init_db(get_settings().database_url)
    db = SessionLocal()
    pw = hash_password("motdepasse-test")
    users = {
        "admin": User(identifiant="admin", nom="Kevin Admin", email="admin@opendevops-groupe.net", role="admin", password_hash=pw),
        "orga": User(identifiant="orga", nom="Aïcha Orga", email="orga@opendevops-groupe.net", role="organisateur", password_hash=pw),
        "orga2": User(identifiant="orga2", nom="Jean Orga2", email="orga2@opendevops-groupe.net", role="organisateur", password_hash=pw),
        "membre": User(identifiant="membre", nom="Moussa Membre", email="membre@opendevops-groupe.net", role="membre", password_hash=pw),
        "autre": User(identifiant="autre", nom="Awa Autre", email="autre@opendevops-groupe.net", role="membre", password_hash=pw),
        "formateur": User(identifiant="formateur", nom="Fatou Formatrice", email="formateur@opendevops-groupe.net", role="formateur", password_hash=pw),
        "formateur2": User(identifiant="formateur2", nom="Yao Formateur", email="formateur2@opendevops-groupe.net", role="formateur", password_hash=pw),
    }
    db.add_all(users.values())
    db.commit()
    db.close()
    app = create_app(start_background=False)
    tmp, fake = env

    def client(who=None):
        c = TestClient(app)
        if who:
            r = c.post("/api/auth/login", json={"identifiant": who, "mot_de_passe": "motdepasse-test"})
            assert r.status_code == 200, r.text
        return c

    return {"client": client, "fake": fake, "tmp": tmp, "ids": {k: u.id for k, u in users.items()}}
