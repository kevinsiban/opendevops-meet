"""Worker de la file d'envoi des e-mails (service « worker » de docker compose) : python -m app.worker

Lit les flux Redis (MEET_REDIS_URL), envoie les e-mails au débit réglé (file_envoi.debit_par_minute)
et réessaie les échecs. Plusieurs workers peuvent tourner : un message n'est envoyé qu'une fois."""

from __future__ import annotations

import logging
import signal
import threading

from . import mailqueue
from .config import get_settings
from .db import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("meet.worker")


def main() -> None:
    s = get_settings()
    if not s.redis_url:
        raise SystemExit("MEET_REDIS_URL manquant : sans Redis, l'API envoie elle-même les e-mails (pas de worker).")
    init_db(s.database_url)
    file = mailqueue.backend()
    mailqueue.reprendre()  # messages restés en base sans copie dans Redis (arrêt brutal)
    arret = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: arret.set())
    file.boucle(arret)
    log.info("Worker arrêté")


if __name__ == "__main__":
    main()
