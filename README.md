# OpenDevOps Meet

Visioconférence interne d'OpenDevOps, construite sur le serveur média open source LiveKit.

| Composant | Rôle |
| --- | --- |
| `livekit` | Serveur média LiveKit (image officielle, non modifiée) : son, vidéo, partage d'écran |
| `egress` | Service d'enregistrement LiveKit : produit les fichiers MP4 |
| `redis` | File de messages entre LiveKit et le service d'enregistrement |
| `api` | API FastAPI (dossier `backend/`) : comptes, salons, invitations, salle d'attente, enregistrements, administration |
| `web` | Caddy : sert l'interface React (dossier `frontend/`), relaie `/api` et `/rtc`, obtient le certificat HTTPS en production |

## Règles d'accès

- **Membre** : rejoint les réunions auxquelles il est invité. Il ne crée pas de salon et ne démarre pas de réunion.
- **Organisateur** : crée ses salons, démarre ses réunions, invite, modère. Il ne voit que les salons qu'il a créés.
- **Administrateur** : voit et gère tous les salons, les comptes et les paramètres.
- **Invité externe** : pas de compte. Il reçoit par e-mail un lien et un code d'accès, puis attend en salle d'attente que l'organisateur l'admette.
- Une réunion ne commence que lorsque l'organisateur (ou un administrateur) la démarre.
- Les invités sont prévenus par e-mail, avec un fichier d'agenda, lors de la création, d'une modification de date, d'une annulation et par un rappel avant le début.
- Un **enregistrement** est téléchargeable par l'organisateur du salon et par les administrateurs pendant **7 jours**. Le fichier est ensuite supprimé du serveur. La durée se règle dans `config/meet.yaml` (section `enregistrements`), 7 jours au maximum.

Ces règles sont appliquées par l'API, et pas seulement masquées dans l'interface. Les tests automatiques les vérifient (`backend/tests`).

## Configuration

### Adresse et port

L'application peut être servie sur n'importe quel port. Trois valeurs du fichier `.env` désignent le même port :

| Variable | Local | Production, port 8443 | Production, port 443 |
| --- | --- | --- | --- |
| `MEET_PORT` | `8080` | `8443` | `443` |
| `MEET_SITE` | `:8080` | `meet.opendevops-groupe.net:8443` | `meet.opendevops-groupe.net` |
| `MEET_PUBLIC_URL` | `http://localhost:8080` | `https://meet.opendevops-groupe.net:8443` | `https://meet.opendevops-groupe.net` |

`MEET_PUBLIC_URL` sert aux liens d'invitation, aux e-mails et à la connexion vidéo. S'il est vide, l'API prend `public_url` dans `config/meet.yaml`. Les ports du flux média se changent avec `LIVEKIT_TCP_PORT` et `LIVEKIT_UDP_PORT`.

En production, Caddy obtient le certificat HTTPS auprès de Let's Encrypt par le port 80 : laissez `ACME_HTTP_PORT=80` et le port 80 ouvert depuis Internet, même si l'application est servie sur un autre port. Sans port 80 joignable, il faut un certificat fourni par vos soins ou un défi DNS, à ajouter dans `frontend/Caddyfile`.

### Fichiers

- `config/meet.yaml` (production) et `config/meet.local.yaml` (essai sur le poste) contiennent l'adresse publique (`public_url`, par défaut `https://meet.opendevops-groupe.net`), le compte de messagerie (`smtp`), les limites par défaut et la durée de conservation des enregistrements. **Aucun secret dans ces fichiers.**
- `.env` contient les secrets : clé de session, clé et secret LiveKit, mot de passe SMTP. Ce fichier est créé par `scripts/generer-secrets`, et il ne doit être ni partagé ni versionné (il est dans `.gitignore`).
- Les limites (participants par salon, réunions simultanées, durée maximale, salle d'attente obligatoire, rappel) se modifient ensuite dans **Administration > Paramètres**.

## Essai sur votre poste Windows

Prérequis : Docker Desktop installé et démarré. Prévoyez 6 Go de mémoire pour Docker si vous testez l'enregistrement. Le premier lancement télécharge environ 2 Go d'images.

Dans PowerShell, depuis le dossier `meet` :

```powershell
# 1. Créer le fichier .env (clés aléatoires, adresse IP du poste détectée)
powershell -ExecutionPolicy Bypass -File scripts\generer-secrets.ps1

# 2. Construire et démarrer (quelques minutes la première fois)
docker compose up -d --build

# 3. Créer votre compte administrateur : le mot de passe est demandé au clavier
docker compose exec api python -m app.cli creer-admin --identifiant kevin.diomande --nom "Kevin Siban Diomandé" --email kevin.diomande@opendevops-groupe.net
```

Ouvrez ensuite **http://localhost:8080** et connectez-vous.

En essai local, les e-mails ne partent pas (`smtp.enabled: false`). Ils sont enregistrés dans `data\mails\` au format `.eml`, que vous ouvrez avec Outlook. Vous y trouvez les liens d'activation des comptes et les invitations, avec leur code d'accès.

### Scénario de test conseillé

1. Dans **Administration > Comptes**, créez un organisateur et un membre. Ouvrez les e-mails d'activation dans `data\mails\` et choisissez leurs mots de passe, dans une fenêtre de navigation privée.
2. Connecté en organisateur, créez un salon « Immédiat » et invitez le membre et une adresse externe quelconque. Vérifiez que les deux e-mails d'invitation apparaissent dans `data\mails\`.
3. Connecté en membre, vérifiez que vous ne voyez que ce salon et que vous ne pouvez pas le démarrer.
4. En organisateur, cliquez **Démarrer**. Dans une autre fenêtre privée, ouvrez le lien d'invitation, saisissez un nom et le code : l'invité apparaît dans la salle d'attente de l'organisateur, qui l'admet.
5. Cliquez **Enregistrer**, parlez une minute, puis **Arrêter l'enregistrement**. Au bout de quelques secondes, le fichier apparaît dans **Administration > Historique**, avec le lien de téléchargement et la date d'expiration.

### Points d'attention en local

- La caméra et le micro ne fonctionnent que sur `http://localhost` ou en `https`. Un autre ordinateur du réseau qui ouvre `http://<IP du poste>:8080` n'aura pas accès à sa caméra : pour cela, il faut le déploiement HTTPS décrit plus bas.
- Si Windows demande d'autoriser Docker sur le pare-feu, acceptez pour les réseaux privés. Le flux média passe par le port UDP 7882.
- L'enregistrement a besoin que `LIVEKIT_NODE_IP`, dans `.env`, soit l'adresse IP du poste sur le réseau local. Le script la détecte. Si votre adresse change (Wi-Fi différent), mettez-la à jour dans `.env`, puis lancez `docker compose up -d`.

### Commandes utiles

```powershell
docker compose ps                    # état des services
docker compose logs -f api           # journal de l'API (egress, livekit, web de même)
docker compose down                  # arrêter (les données restent dans data\ et dans le volume des enregistrements)
docker compose up -d --build         # redémarrer après une modification
```

## Déploiement sur un serveur (production)

1. Faites pointer `meet.opendevops-groupe.net` vers l'adresse IP publique du serveur.
2. Ouvrez sur le pare-feu : TCP 80 (certificat), le port choisi pour l'application (`MEET_PORT`, par exemple 8443 ou 443), TCP 7881 et UDP 7882 (média).
3. Copiez le dossier, puis lancez `sh scripts/generer-secrets.sh`. Dans `.env`, passez à la partie « Production » : `MEET_CONFIG_FILE=meet.yaml`, `MEET_PORT`, `MEET_SITE` et `MEET_PUBLIC_URL` avec le même port (tableau plus haut), `ACME_HTTP_PORT=80`, `LIVEKIT_NODE_IP=<IP publique>`. Renseignez aussi `SMTP_PASSWORD`.
4. Vérifiez la section `smtp` de `config/meet.yaml`.
5. Donnez le dossier des données au service : `mkdir -p data && sudo chown 10001 data`.
6. Lancez `docker compose up -d --build`, puis créez l'administrateur comme ci-dessus. Caddy obtient le certificat HTTPS tout seul et redirige `http://` vers l'adresse en `https://`. L'application répond ensuite à l'adresse de `MEET_PUBLIC_URL`, par exemple `https://meet.opendevops-groupe.net:8443`.
7. Dans **Administration > Paramètres**, cliquez **Envoyer un e-mail de test**.

Pour fixer les versions LiveKit en production, renseignez `LIVEKIT_VERSION` et `EGRESS_VERSION` dans `.env` (par défaut : `latest`).

## Exploitation

- **Sauvegarde** : `data/meet.db` (comptes, salons, historique). Les enregistrements sont temporaires et ne se sauvegardent pas.
- **Mot de passe oublié** : un administrateur envoie un nouveau lien depuis **Comptes > Actions**. La commande `creer-admin` remet aussi un mot de passe administrateur.
- **Purge des enregistrements** : automatique, vérifiée chaque minute par l'API.
- **Tests** : `cd backend && pip install -r requirements.txt -r requirements-dev.txt && python -m pytest`.
- **Documentation de l'API** : `/api/docs`.

## Limites de cette version

- Pas de chiffrement de bout en bout : il empêcherait l'enregistrement, puisque le serveur ne pourrait plus lire le flux.
- Pas de relais TURN intégré. Un participant derrière un pare-feu qui bloque l'UDP passe par le port TCP 7881.
- La base est créée au premier démarrage, sans outil de migration. Une évolution du schéma demandera d'ajouter Alembic.
