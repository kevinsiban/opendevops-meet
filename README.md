# OpenDevOps Meet

Visioconférence interne d'OpenDevOps, construite sur le serveur média open source LiveKit.

| Composant | Rôle |
| --- | --- |
| `livekit` | Serveur média LiveKit (image officielle, non modifiée) : son, vidéo, partage d'écran |
| `egress` | Service d'enregistrement LiveKit : produit les fichiers MP4 |
| `redis` | File de messages entre LiveKit et le service d'enregistrement |
| `api` | API FastAPI (dossier `backend/`) : comptes, salles de réunions, invitations, salle d'attente, enregistrements, administration |
| `web` | Caddy : sert l'interface React (dossier `frontend/`), relaie `/api` et `/rtc`, obtient le certificat HTTPS en production |

## Règles d'accès

- **Membre** : rejoint les réunions auxquelles il est invité. Il ne crée pas de salle de réunion et ne démarre pas de réunion.
- **Organisateur** : crée ses salles de réunions et ses classes virtuelles, démarre ses réunions et ses sessions, invite, modère. Il ne voit que les salles de réunions qu'il a créées et les classes qu'il anime (créateur ou co-formateur).
- **Formateur** : crée ses classes virtuelles, anime les sessions, suit l'assiduité. Il ne voit que les classes qu'il anime (créateur ou co-formateur).
- **Administrateur** : voit et gère toutes les salles de réunions, les comptes et les paramètres.
- **Suppression d'une salle de réunion** (son organisateur ou un administrateur, aussi depuis Administration → Salles de réunions) : définitive, elle efface ses réunions passées, présences, enregistrements et fichiers partagés, fichiers compris. Les invités d'une réunion à venir sont prévenus. Refusée pendant une réunion en cours ; une session de classe se supprime depuis sa classe.
- **Suppression d'un compte** (administrateur, Administration → Utilisateurs → Actions) : ses salles de réunions et ses classes passent à l'administrateur qui supprime (réunions, enregistrements et apprenants conservés) ; ses inscriptions comme apprenant restent valables par son adresse e-mail ; il est retiré des classes qu'il co-anime. Impossible sur son propre compte. Pour une interruption temporaire, désactivez plutôt le compte.
- **Invité externe** : pas de compte. Il reçoit par e-mail un lien et un code d'accès, puis attend en salle d'attente que l'organisateur l'admette.
- Une réunion ne commence que lorsque l'organisateur (ou un administrateur) la démarre.
- Les invités sont prévenus par e-mail, avec un fichier d'agenda, lors de la création, d'une modification de date, d'une annulation, par un rappel avant le début, et dès que l'organisateur démarre la réunion (e-mail « La réunion a commencé » avec le lien et le code d'accès ; pas envoyé à celui qui démarre).
- Un **enregistrement** est téléchargeable par l'organisateur de la salle de réunion et par les administrateurs pendant **7 jours**. Le fichier est ensuite supprimé du serveur. La durée se règle dans `config/meet.yaml` (section `enregistrements`), 7 jours au maximum.

Ces règles sont appliquées par l'API, et pas seulement masquées dans l'interface. Les tests automatiques les vérifient (`backend/tests`).

## Adresses des salles de réunions et des classes

Les adresses portent une référence aléatoire de 22 caractères, pas un numéro : `/salons/<référence>/modifier`, `/reunion/<référence>`, `/classes/<référence>`. On ne peut pas en déduire celle d’une autre salle ou d’une autre classe, et les droits d’accès restent vérifiés. Les salles et classes existantes reçoivent leur référence au premier démarrage. Un ancien lien par numéro ouvre encore la page pour qui y a déjà accès, puis l’adresse est remplacée par la référence.

## Classes virtuelles

Menu **Mes classes**. L’adresse d’une classe porte une référence aléatoire (`/classes/hncvxxaxzfgaf54ejabjaz`), pas son numéro : on ne peut pas en déduire celle d’une autre classe. Un ancien lien `/classes/<numéro>`, déjà envoyé par e-mail, ouvre encore la classe pour ses formateurs et ses inscrits, puis l’adresse est remplacée par la référence. Une classe est créée par un **formateur** ou un **administrateur** ; ses co-formateurs (comptes formateur ou administrateur) la gèrent aussi.

- **Sessions** : créées en série (date de début, jours, heure, durée, nombre), puis ajoutées, déplacées ou annulées une à une. Chaque session est une salle de réunion : démarrage par un formateur, rappel par e-mail, enregistrement, modération.
- **Apprenants** : chacun reçoit par e-mail un **lien personnel** (`/c/…`), **sans compte Meet** à créer : sa classe, ses sessions, ses supports et ses rediffusions. Pour entrer dans une session démarrée, il saisit le **code d’accès** de la session (dans ses e-mails d’inscription, de rappel et de démarrage) et entre aussitôt ; **sans le code**, il demande l’accès et un formateur l’admet depuis la session (onglet **Attente**). Sa présence est comptée à son nom. Le formateur voit le code de chaque session dans la fiche de la classe, pour le donner à un apprenant qui ne l’a plus. Un apprenant qui a un compte Meet peut aussi passer par « Mes classes ». Retirer l’apprenant révoque le lien.
- **Mode cours** (activé dans chaque session, désactivable pendant la session) : seuls les formateurs publient caméra, micro et écran. Un apprenant lève la main ; le formateur lui donne la parole (micro et caméra, ou micro seul) puis la reprend. La discussion reste ouverte à tous.
- **Émargement** : présent à partir du seuil de la classe (75 % par défaut) de la durée réelle de la session, reconnexions cumulées ; partiel en dessous ; absent sans connexion. Le formateur corrige un statut, exporte le CSV ou imprime la feuille (enregistrable en PDF par le navigateur). Pendant la session, l'onglet **Présents** montre qui manque.
- **Supports de cours** : déposés par les formateurs (50 Mo au plus par fichier), téléchargeables par les apprenants pendant toute la classe.
- **Rediffusions** : si la classe enregistre ses sessions (réglage par défaut), chaque apprenant inscrit télécharge la rediffusion pendant la durée de conservation des enregistrements (7 jours), puis le fichier est supprimé.
- **Archiver** une classe annule ses sessions à venir (les apprenants sont prévenus) et coupe les liens personnels.
- **Affectation aux sessions** (fiche de la classe > Apprenants > **Affectation aux sessions**) : quand tous les apprenants ne suivent pas toutes les sessions. Une **grille** apprenants × sessions (un clic affecte ou retire), une vue **par session** (glisser-déposer, ou menu « Déplacer vers » au clavier et sur téléphone) et les **groupes** (A, B…). Une session est ouverte à tous ou réservée à un groupe, avec un nombre de **places** : au-delà, l’apprenant passe en **liste d’attente** et le premier en attente prend la place qui se libère. Un retrait fait à la main n’est pas annulé par un changement de groupe. Dès la première affectation, un apprenant ne voit, ne rejoint, n’est convoqué, émargé et ne télécharge la rediffusion que pour ses sessions ; une classe créée avant garde le fonctionnement d’avant (toutes les sessions pour tous) jusqu’à ce premier changement. **Enregistrer et prévenir** écrit seulement aux apprenants dont les sessions ont changé. Export Excel des affectations.
- **Import Excel ou CSV** (Apprenants > **Importer (Excel)**) : colonnes Nom, Prénom, E-mail (obligatoire), Organisation, Groupe, Sessions (« 1, 3, 5-8 » ou « toutes » ; vide : les sessions du groupe). Les colonnes sont reconnues d’après leur titre et se corrigent à la main. Chaque ligne est vérifiée (adresse invalide, doublon, déjà inscrit, compte Meet reconnu, groupe inconnu, session inconnue, session complète) et se corrige avant validation ; les lignes en erreur ne sont pas importées. Un modèle Excel de la classe se télécharge depuis la page d’import. Le fichier n’est pas gardé sur le serveur.
- **E-mails aux apprenants choisis** (fiche de la classe > Apprenants) : recherche par nom, e-mail ou organisation, filtres « Non prévenus » et « Sessions changées », sélection d’un ou plusieurs apprenants (ou de tous ceux affichés), puis **Envoyer un e-mail** : inscription (lien personnel et calendrier) ou liste détaillée des sessions, **maintenant** ou **à une date et une heure précises** (180 jours au plus). Un envoi programmé s’affiche dans la fiche jusqu’à son départ (**Envoyer maintenant**, **Annuler l’envoi**) ; au départ, chaque e-mail est recalculé (sessions à jour) et un apprenant retiré entre-temps ne reçoit rien.
- **Rapport d’envoi** (fiche de la classe > **Rapport d’envoi**) : e-mails envoyés, taux de remise, échecs, envois programmés ; chaque envoi groupé avec sa progression ; pour chaque apprenant, son état (reçu, échec avec l’erreur, programmé, aucun e-mail), le nombre d’e-mails reçus et le dernier. Export CSV, une ligne par e-mail. « Envoyé » veut dire accepté par le serveur de messagerie.
- **Tableau blanc** (bouton de la barre, pour les animateurs, dans une session comme dans une réunion) : une page blanche partagée à la place du partage d’écran, vue par tous et **dans l’enregistrement**. Crayon (couleurs, trois épaisseurs), gomme, texte, plusieurs pages, effacer la page. Dessinent : l’animateur qui l’a ouvert, les autres animateurs et un apprenant à qui l’on a donné la parole. Une personne qui arrive en cours de route voit le tableau tel qu’il est. Chaque page se télécharge en PNG ; dans une classe, **Vers les supports** enregistre toutes les pages dans les supports de cours, rattachées à la session. Le contenu reste dans le navigateur de l’animateur : il le retrouve en rouvrant le tableau.
- **Sondages** (onglet **Sondages** de la session) : le formateur prépare des questions dans la fiche de la classe (carte Sondages), ou les crée pendant la session. Choix unique, choix multiples ou réponse courte ; compte à rebours facultatif ; réponses nominatives ou anonymes. Une question lancée s’ouvre d’elle-même chez chaque participant, qui peut changer d’avis tant qu’elle est ouverte. Le formateur voit les résultats en direct et décide de les montrer à tous. Une question préparée reste disponible pour les sessions suivantes. Résultats par session dans la fiche de la classe, et export Excel (synthèse et réponses ; pas de noms pour un sondage anonyme).
- **Rediffusions côté formateur** : le tableau des sessions propose de télécharger directement l’enregistrement de chaque session, pendant sa durée de conservation.
- **Supprimer** une classe (son créateur ou un administrateur ; les co-formateurs archivent seulement) l'efface définitivement avec tout ce qui s'y rattache : sessions, réunions, présences, émargement, apprenants, supports, rediffusions et fichiers partagés, fichiers compris. Les apprenants des sessions à venir sont prévenus. Refusé pendant une session en cours.

## Effets de caméra

Flou (léger ou fort) et arrière-plans, choisis dans l'aperçu avant d'entrer et pendant la réunion (bouton à côté de la caméra).

- Le traitement se fait **dans le navigateur** de chaque participant (bibliothèque `@livekit/track-processors`, modèle MediaPipe) : le serveur ne reçoit que l'image déjà traitée, et l'enregistrement montre l'effet.
- **Administration > Paramètres** : autoriser ou non le flou, le catalogue d'images, l'image personnelle ; activer le flou par défaut pour les invités externes ; ajouter ou retirer les images du catalogue (JPG, PNG ou WebP, 5 Mo au plus).
- Chaque **salle de réunion** et chaque **classe** propose un arrière-plan par défaut, appliqué à l'arrivée ; chacun peut le changer ou le retirer.
- **Mon image** reste dans le navigateur du participant : elle n'est jamais envoyée au serveur. Le choix est gardé dans le navigateur pour les réunions suivantes.
- Navigateurs : les navigateurs récents basés sur Chromium (Chrome, Edge) gèrent les effets. Ailleurs, le menu l'indique et la caméra reste sans effet.
- Fichiers du modèle : `npm run build` copie le moteur MediaPipe dans `public/mediapipe/` et télécharge le modèle (`selfie_segmenter.tflite`) depuis le serveur de Google. Sans accès Internet à la compilation, le navigateur charge ces fichiers depuis leurs serveurs d'origine.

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
- Les limites (participants par salle de réunion, réunions simultanées, durée maximale, salle d'attente obligatoire, rappel) se modifient ensuite dans **Administration > Paramètres**.

### File d'envoi des e-mails

Les e-mails des salles de réunions et des classes (invitations, inscriptions, modifications, annulations, rappels, démarrages, affectations) passent par une **file d'envoi** : chaque envoi groupé est un lot dont la **barre de progression** s'affiche dans la fiche de la classe, la page de la salle de réunion et « Mes salles de réunions » (**Suivre l'envoi** : détail par destinataire, pause, reprise, annulation des envois restants, relance des échecs). Démarrages, rappels et annulations passent avant les autres. Chaque e-mail est essayé 3 fois (après 2, 10 puis 30 minutes) et n'est jamais envoyé deux fois. Le débit vers le serveur SMTP est limité (20 e-mails par minute par défaut, section `file_envoi` de `config/meet.yaml`).

Deux modes :

- **Sans Redis** (par défaut, `MEET_REDIS_URL` vide) : l'API envoie elle-même, depuis une file en mémoire. Les e-mails non partis sont repris au redémarrage de l'API (ils sont en base).
- **Avec Redis** (réglage de production) : `MEET_REDIS_URL=redis://redis:6379/1` et `COMPOSE_PROFILES=file-redis` dans `.env`, puis `docker compose up -d --build` (le profil démarre le service worker). Le `.env` n'étant pas dans GitHub, `sh scripts/generer-secrets.sh --production` le crée sur le serveur à partir de `.env.example` (clés générées, `meet.yaml`, file Redis et worker) ; sur un `.env` existant, il garde les clés et ajoute seulement les réglages de production absents ou vides. `deploy/docker/install.sh` l'appelle. L'API met en file ; le service **worker** envoie (flux Redis avec groupe de consommateurs ; un worker arrêté voit ses e-mails repris au bout de 5 minutes). Le service redis garde ses données (journal AOF, volume `redis_data`). Les deux réglages vont ensemble : ne lancez pas le worker sans `MEET_REDIS_URL`, ni l'inverse. Le worker partage `data/meet.db` avec l'API : sur Docker Desktop (Windows), restez de préférence sans Redis, le partage d'une base SQLite entre deux conteneurs y étant moins sûr.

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
2. Connecté en organisateur, créez une salle de réunion « Immédiat » et invitez le membre et une adresse externe quelconque. Vérifiez que les deux e-mails d'invitation apparaissent dans `data\mails\`.
3. Connecté en membre, vérifiez que vous ne voyez que cette salle de réunion et que vous ne pouvez pas la démarrer.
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

## Installation sur un serveur de production (Debian 12)

Deux modes, au choix, avec le même fichier de paramètres :

```bash
cp deploy/install.conf.example deploy/install.conf   # domaine, port, IP publique, ports média, enregistrement
```

Avant de lancer l'un ou l'autre :
- Faites pointer `meet.opendevops-groupe.net` vers l'adresse IP publique du serveur.
- Ouvrez le pare-feu : TCP 80 (certificat HTTPS), le port de l'application (`PORT`, 443 ou un autre comme 8443), TCP 7881 et UDP 7882 (média).

### Mode natif, sans Docker

```bash
# l'interface se compile une fois, sur votre poste ou sur le serveur (Node 20 ou plus récent)
(cd frontend && npm ci && npm run build)
sudo bash deploy/debian/install.sh
sudo meet-admin creer-admin --identifiant kevin.diomande --nom "Kevin Siban Diomandé" --email kevin.diomande@opendevops-groupe.net
```

Ce que fait le script :

| Élément | Installation | Service systemd |
| --- | --- | --- |
| LiveKit | binaire officiel (`get.livekit.io`) | `livekit` |
| Redis | paquet Debian | `redis-server` |
| API | Python 3 et environnement virtuel dans `/opt/meet` | `meet-api` |
| Interface et HTTPS | fichiers statiques dans `/opt/meet/www`, Caddy (paquet Debian) | `caddy` |
| Enregistrement | image LiveKit egress dans un conteneur **Podman** (pas Docker). LiveKit déconseille de l'installer hors conteneur | `meet-egress` |

Les fichiers sont rangés ainsi :
- **Configuration** : `/etc/meet/meet.yaml`. C'est ici que vous réglez `smtp` et la durée de conservation des enregistrements.
- **Secrets** : `/etc/meet/meet.env`, générés une fois et jamais affichés. Renseignez-y `SMTP_PASSWORD`, puis lancez `sudo systemctl restart meet-api`.
- **Données** : `/var/lib/meet`, qui contient la base et les enregistrements.
- **Journaux** : `journalctl -u meet-api -u livekit -u meet-egress -u caddy -f`.
- **Mise à jour** : copiez la nouvelle version du dossier, recompilez l'interface et relancez `sudo bash deploy/debian/install.sh`. Les secrets, la base et les enregistrements sont conservés.

### Mode Docker

```bash
sudo bash deploy/docker/install.sh
docker compose exec api python -m app.cli creer-admin --identifiant kevin.diomande --nom "Kevin Siban Diomandé" --email kevin.diomande@opendevops-groupe.net
```

Ce que fait le script :
- Si Docker ou le plugin Compose sont absents, il installe Docker Engine depuis le dépôt officiel de Docker pour Debian.
- Il crée `.env` avec les clés et les valeurs de production tirées de `install.conf`.
- Il donne le dossier `data` au service de l'API, puis lance `docker compose up -d --build`. Avec `ENREGISTREMENT=non`, le service egress n'est pas démarré.

Renseignez ensuite `SMTP_PASSWORD` dans `.env`, puis lancez `docker compose up -d`.

Dans les deux modes, Caddy obtient le certificat HTTPS tout seul. Dans **Administration > Paramètres**, cliquez **Envoyer un e-mail de test**.

## Récupérer le code sur le serveur (GitHub)

GitHub refuse le mot de passe du compte pour `git clone` en HTTPS. Sur un serveur, utilisez une **clé de déploiement** : elle est en lecture seule et limitée à ce dépôt. Ne collez jamais une clé ou un jeton dans un ticket ou une conversation.

1. Sur le serveur, créez la clé et affichez sa partie publique :
   ```bash
   ssh-keygen -t ed25519 -C "deploy opendevops-meet" -f ~/.ssh/opendevops_meet -N ""
   cat ~/.ssh/opendevops_meet.pub
   ```
2. Sur GitHub, ouvrez le dépôt, puis **Settings > Deploy keys > Add deploy key**. Collez le contenu du fichier `.pub` et laissez « Allow write access » décoché.
3. Sur le serveur, indiquez à SSH quelle clé utiliser, puis clonez :
   ```bash
   printf 'Host github.com\n  IdentityFile ~/.ssh/opendevops_meet\n  IdentitiesOnly yes\n' >> ~/.ssh/config
   chmod 600 ~/.ssh/config
   git clone git@github.com:kevinsiban/opendevops-meet.git
   ```
   Les mises à jour se font ensuite avec `git pull`.

Autre possibilité : un jeton d'accès « fine-grained » (**Settings > Developer settings > Personal access tokens**), limité à ce dépôt, avec **Contents : Read-only** et une date d'expiration. Il se colle à la place du mot de passe au moment du `git clone` en HTTPS.

## Certificat HTTPS

### Par défaut : Let's Encrypt, sans rien à faire

Caddy obtient le certificat de `meet.opendevops-groupe.net` au premier démarrage, puis le renouvelle tout seul. Trois conditions :
- le nom pointe vers l'adresse IP publique du serveur. Les deux commandes `dig +short meet.opendevops-groupe.net` et `curl -s https://ifconfig.me` doivent afficher la même adresse ;
- Let's Encrypt doit pouvoir joindre Caddy, soit sur le port **80** (validation HTTP), soit sur le port **443** quand l'application y est servie (validation TLS) ;
- aucun autre programme ne répond à la place de Caddy sur ces ports.

Pour suivre l'obtention du certificat :
```bash
docker compose logs -f web 2>&1 | grep -iE 'certificate obtained|challenge failed'   # mode Docker
journalctl -u caddy -f | grep -iE 'certificate obtained|challenge failed'             # mode natif
```
Le message « certificate obtained successfully » confirme le succès. Des lignes « acme-staging » après un échec sont normales : Caddy se rabat sur le serveur de test de Let's Encrypt, puis il revient au vrai certificat dès qu'une validation réussit.

### Le port 80 ou 443 est déjà utilisé par un autre serveur web

Symptômes :
- au démarrage : `failed to bind host port 0.0.0.0:80/tcp: address already in use` ;
- dans le navigateur : `SSL_ERROR_INTERNAL_ERROR_ALERT`, parce que Caddy n'a pas encore de certificat ;
- dans le journal : `challenge failed` avec `404` (validation HTTP) ou `Server only speaks HTTP, not TLS` (validation TLS).

1. Repérez le programme qui occupe le port :
   ```bash
   sudo ss -ltnp 'sport = :80'
   sudo ss -ltnp 'sport = :443'
   ```
   S'il ne sert à rien (un Apache installé par défaut, par exemple), arrêtez-le avec `sudo systemctl disable --now apache2` et relancez `docker compose up -d`. S'il sert d'autres sites, gardez-le et suivez les étapes 2 à 5.
2. Dans `.env`, mettez `ACME_HTTP_PORT=18080`. Caddy reçoit alors les validations sur ce port, en local.
3. Faites relayer les validations par le serveur web existant.

   **nginx** : créez `/etc/nginx/sites-available/meet`.
   ```nginx
   server {
       listen 80;
       server_name meet.opendevops-groupe.net;
       location /.well-known/acme-challenge/ {
           proxy_pass http://127.0.0.1:18080;
           proxy_set_header Host $host;
       }
       location / { return 301 https://$host:8443$request_uri; }
   }
   ```
   ```bash
   sudo ln -s /etc/nginx/sites-available/meet /etc/nginx/sites-enabled/meet
   sudo nginx -t && sudo systemctl reload nginx
   ```

   **Apache** : activez le relais avec `sudo a2enmod proxy proxy_http`, puis créez `/etc/apache2/sites-available/meet.conf`.
   ```apache
   <VirtualHost *:80>
       ServerName meet.opendevops-groupe.net
       ProxyPreserveHost On
       ProxyPass /.well-known/acme-challenge/ http://127.0.0.1:18080/.well-known/acme-challenge/
       Redirect permanent / https://meet.opendevops-groupe.net:8443/
   </VirtualHost>
   ```
   ```bash
   sudo a2ensite meet && sudo apachectl configtest && sudo systemctl reload apache2
   ```
   Remplacez `8443` par le port de l'application (`PORT` dans `deploy/install.conf`).
4. Vérifiez que le relais arrive bien à Caddy :
   ```bash
   docker compose up -d
   curl -sI http://meet.opendevops-groupe.net/.well-known/acme-challenge/test | grep -i '^server'
   ```
   La réponse doit être `Server: Caddy`. Sinon, un autre bloc du serveur web capte encore le domaine : vérifiez la liste des sites actifs (`ls /etc/nginx/sites-enabled` ou `ls /etc/apache2/sites-enabled`).
5. Relancez la demande sans attendre la tentative suivante, puis suivez le journal (voir plus haut) :
   ```bash
   docker compose restart web
   ```

En **mode natif**, le relais est le même. Caddy écoute alors le port 80 lui-même : s'il est pris, laissez le serveur web existant relayer vers un port local libre, déclaré avec `http_port` dans les options globales de `/etc/caddy/Caddyfile`.

### Utiliser votre propre certificat

Il vous faut deux fichiers PEM : `fullchain.pem` (le certificat et les intermédiaires) et `privkey.pem` (la clé privée). Avec votre propre certificat, Let's Encrypt et le port 80 ne servent plus. En revanche, le renouvellement est à votre charge : remplacez les fichiers, puis rechargez Caddy.

**Mode natif**
```bash
sudo install -d -o root -g caddy -m 0750 /etc/meet/tls
sudo install -o root -g caddy -m 0644 fullchain.pem /etc/meet/tls/fullchain.pem
sudo install -o root -g caddy -m 0640 privkey.pem /etc/meet/tls/privkey.pem
```
Dans `/etc/caddy/Caddyfile`, ajoutez après `encode gzip` :
```
	tls /etc/meet/tls/fullchain.pem /etc/meet/tls/privkey.pem
```
```bash
sudo caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile
sudo systemctl reload caddy
```
Attention : relancer `deploy/debian/install.sh` réécrit `/etc/caddy/Caddyfile`. Il faut alors rajouter cette ligne.

**Mode Docker**
1. Placez les fichiers dans `meet/certs/` et ajoutez `certs/` à `.gitignore`, pour que la clé ne soit jamais versionnée.
2. Dans `docker-compose.yml`, service `web`, ajoutez le volume `- ./certs:/certs:ro`.
3. Dans `frontend/Caddyfile`, ajoutez `tls /certs/fullchain.pem /certs/privkey.pem` après `encode gzip`.
4. Relancez : `docker compose up -d --build web`.

## Dépannage de la visio en production

### On entre dans la réunion, puis on est déconnecté au bout de quelques secondes

La connexion à la page et la signalisation fonctionnent, mais le flux audio et vidéo n'arrive pas à s'établir. LiveKit coupe alors la session. Dans la console du navigateur (F12), on voit en général « could not establish pc connection » ou « ICE failed ».

**1. Adresse IP annoncée par LiveKit (cause la plus fréquente)**

LiveKit doit annoncer l'adresse IP publique du serveur. Avec `127.0.0.1`, le navigateur cherche le flux sur son propre poste.
```bash
grep '^LIVEKIT_NODE_IP=' .env          # mode Docker (cette ligne ne contient pas de secret)
curl -4 -s https://ifconfig.me; echo  # adresse publique du serveur
```
Si les deux adresses diffèrent, corrigez la valeur (remplacez l'adresse d'exemple par celle affichée par `ifconfig.me`) :
```bash
sed -i 's/^LIVEKIT_NODE_IP=.*/LIVEKIT_NODE_IP=180.149.197.182/' .env
docker compose up -d livekit
```
Le script `deploy/docker/install.sh` fait cette correction tout seul : quand `IP_PUBLIQUE` est vide dans `install.conf`, il détecte l'adresse, et il remplace un `127.0.0.1` resté dans un `.env` existant.

En **mode natif**, l'adresse est dans `/etc/meet/livekit.yaml`. Indiquez `IP_PUBLIQUE` dans `deploy/install.conf` et relancez `sudo bash deploy/debian/install.sh`. Si `IP_PUBLIQUE` reste vide, LiveKit détermine lui-même son adresse publique (`use_external_ip`).

**2. Ports média fermés**

Le flux passe par le port UDP 7882, ou à défaut par le port TCP 7881 (valeurs de `LIVEKIT_UDP_PORT` et `LIVEKIT_TCP_PORT`).
```bash
sudo ss -lunp | grep 7882
sudo ss -ltnp | grep 7881
sudo ufw status 2>/dev/null; sudo iptables -L INPUT -n | head -20
```
S'ils sont filtrés, ouvrez-les sur le serveur :
```bash
sudo ufw allow 7881/tcp
sudo ufw allow 7882/udp
```
Ouvrez-les aussi sur le pare-feu de l'hébergeur, souvent réglé dans son interface web.

**3. Journal de LiveKit**

Reproduisez la déconnexion, puis :
```bash
docker compose logs --since 5m livekit 2>&1 | grep -iE 'ice|fail|disconnect|participant|error' | tail -30   # mode Docker
journalctl -u livekit --since "5 min ago" | grep -iE 'ice|fail|disconnect|participant|error' | tail -30     # mode natif
```

## Tester l'envoi des e-mails en production

Les commandes ci-dessous sont celles du mode Docker, lancées sur le serveur depuis le dossier `meet`. L'équivalent en mode natif est donné en fin de section.

**1. Vérifier la configuration**
- `.env` doit contenir `MEET_CONFIG_FILE=meet.yaml`. Avec `meet.local.yaml`, les e-mails ne partent pas : ils sont enregistrés dans `data/mails`.
- Dans `config/meet.yaml`, la section `smtp` doit avoir `enabled: true`, avec le bon `host` et le bon `port`. `security` vaut `starttls` pour le port 587 et `ssl` pour le port 465.
- `username` et `from_address` doivent désigner le même compte, ou une adresse que ce compte a le droit d'utiliser (voir l'erreur 553 plus bas).
- `SMTP_PASSWORD` doit être renseigné. Pour le vérifier sans afficher la valeur :
  ```bash
  grep -c '^SMTP_PASSWORD=.\+' .env     # doit afficher 1
  ```
- Après toute modification :
  ```bash
  docker compose up -d --force-recreate api
  ```

**2. Tester la connexion au serveur de messagerie, depuis le conteneur de l'API**
```bash
docker compose exec api python -c "
import smtplib, ssl
s = smtplib.SMTP('smtp.opendevops-groupe.net', 587, timeout=15)
s.starttls(context=ssl.create_default_context())
print('Connexion et chiffrement : OK')
s.quit()"
```
Adaptez l'hôte et le port. Pour le port 465, utilisez `smtplib.SMTP_SSL('…', 465, timeout=15)`, sans `starttls`.

**3. Envoyer un e-mail de test depuis l'application**
1. Ouvrez **Administration > Paramètres**. Le bloc « E-mails » doit indiquer « Mot de passe : défini ».
2. Cliquez **Envoyer un e-mail de test**. Il part vers l'adresse de votre compte administrateur.
3. Suivez l'envoi dans le journal :
   ```bash
   docker compose logs --since 5m api 2>&1 | grep -iE 'meet.mail|smtp|Échec' | tail -20
   ```

**4. Tester le parcours réel**
1. Créez un compte de test : l'e-mail d'activation doit arriver.
2. Créez une salle de réunion programmée en invitant une adresse externe à laquelle vous avez accès : l'invitation doit arriver avec le lien, le code et le fichier d'agenda.
3. Changez l'heure de la salle de réunion : un e-mail « Réunion modifiée » doit arriver.
4. Supprimez la salle de réunion : un e-mail « Réunion annulée » doit arriver.

**Erreurs fréquentes**

| Message dans le journal | Cause | Correction |
| --- | --- | --- |
| `timed out`, `Connection refused` | Port d'envoi bloqué en sortie, par le pare-feu ou par l'hébergeur | Faites ouvrir le port 587 (ou 465) par l'hébergeur, ou changez de port |
| `535 Authentication failed` | Identifiant ou mot de passe refusé | Vérifiez `username` et `SMTP_PASSWORD` |
| `553 … Sender address rejected: not owned by user …` | `from_address` n'appartient pas au compte connecté (`username`) | Mettez la même adresse dans `username` et `from_address`, ou utilisez un compte dédié |
| Erreur de certificat | Le nom d'hôte ne correspond pas au certificat du serveur de messagerie | Utilisez le nom d'hôte exact donné par le fournisseur |

Pour l'erreur 553, le mieux est un compte d'envoi propre à Meet, par exemple `meet@opendevops-groupe.net` ou `no-reply@opendevops-groupe.net` :
1. Créez-le chez votre fournisseur de messagerie.
2. Mettez cette adresse dans `username` et `from_address`.
3. Mettez son mot de passe dans `SMTP_PASSWORD`.
4. Ajoutez dans la zone DNS de `opendevops-groupe.net` les entrées SPF et DKIM du fournisseur.

En attendant, vous pouvez expédier avec l'adresse du compte existant. Les invités verront alors ce domaine comme expéditeur.

**Les invitations d'une salle de réunion ne sont pas arrivées**

Les invitations partent une seule fois, à la création de la salle de réunion (puis à chaque modification de date, à l'annulation, au rappel et au démarrage de la réunion). Si l'envoi a échoué à ce moment-là, par exemple avant une correction de la section `smtp`, il n'est pas retenté automatiquement.

1. Ouvrez la salle de réunion, puis **Modifier**. Le bloc « Notification par e-mail » indique « N invité(s) sur N prévenu(s) par e-mail ».
2. Cliquez **Renvoyer les invitations**, réservé à l'organisateur de la salle de réunion et aux administrateurs. Le résultat s'affiche en haut de la page.
3. Contrôlez le journal : chaque envoi y laisse une trace.
   ```bash
   docker compose logs --since 5m api 2>&1 | grep -iE 'meet.mail' | tail -10
   ```
   - `Notification « invitation » de la salle de réunion N : X invité(s)` : l'envoi est lancé.
   - `E-mail envoyé : … -> adresse` : le serveur de messagerie a accepté l'e-mail. S'il n'arrive pas, cherchez dans le courrier indésirable du destinataire.
   - `Échec …` : la raison suit, voir le tableau des erreurs ci-dessus.

Pour voir, directement dans la base, combien d'invités ont été prévenus pour les dernières salles de réunions :
```bash
docker compose exec api python -c "
import sqlite3
db = sqlite3.connect('/data/meet.db')
for r in db.execute('''select r.id, r.nom, r.type, count(i.id), sum(i.notifie_at is not null)
                       from rooms r left join room_invites i on i.room_id = r.id
                       group by r.id order by r.id desc limit 5'''):
    print('salle de réunion %s « %s » (%s) : %s invité(s), %s notifié(s)' % r)"
```
« 0 invité » signifie que l'adresse n'a pas été ajoutée à la salle de réunion. Dans le formulaire, elle doit apparaître sous forme de pastille (bouton « Ajouter » ou touche Entrée) avant le clic sur « Créer ».

Attention : `docker compose up -d --force-recreate api`, comme toute recréation du conteneur, efface le journal précédent de l'API. Relevez les lignes d'erreur avant de recréer le conteneur.

**E-mails en courrier indésirable.** Vérifiez SPF, DKIM et DMARC pour le domaine expéditeur. Dans Gmail, « Afficher l'original » indique si chacun est passé.

**Mode natif.** Les mêmes étapes s'appliquent, avec ces équivalents :
- configuration : `/etc/meet/meet.yaml` et `/etc/meet/meet.env`, puis `sudo systemctl restart meet-api` ;
- test de connexion : `/opt/meet/venv/bin/python -c "…"` ;
- journal : `journalctl -u meet-api --since "5 min ago"`.

## Dépannage du poste Windows (Docker Desktop)

**`request returned 500 Internal Server Error … dockerDesktopLinuxEngine`**

C'est le moteur Docker qui ne répond pas, et non le projet. Si `docker version` n'affiche pas de section `Server`, procédez dans l'ordre :
1. Quittez Docker Desktop (clic droit sur l'icône, puis « Quit Docker Desktop »).
2. Dans PowerShell, lancez `wsl --shutdown`.
3. Relancez Docker Desktop et attendez « Engine running ».
4. Si cela ne suffit pas, lancez `wsl --update` dans PowerShell en administrateur.
5. En dernier recours, utilisez le menu « Troubleshoot » de Docker Desktop.

Si `docker version` affiche `OS/Arch: windows/amd64` dans la section `Server`, passez en « Linux containers » depuis l'icône Docker.

## Exploitation

- **Sauvegarde** : `data/meet.db` (comptes, salles de réunions, classes, émargements, affectations, historique des envois d'e-mails), `data/supports/` (supports de cours) et `data/arriere-plans/` (catalogue d’arrière-plans). Les enregistrements sont temporaires et ne se sauvegardent pas.
- **Mot de passe oublié** : un administrateur envoie un nouveau lien depuis **Comptes > Actions**. La commande `creer-admin` remet aussi un mot de passe administrateur.
- **Purge des enregistrements** : automatique, vérifiée chaque minute par l'API.
- **Tests** : `cd backend && pip install -r requirements.txt -r requirements-dev.txt && python -m pytest`.
- **Documentation de l'API** : `/api/docs`.

## Limites de cette version

- Pas de chiffrement de bout en bout : il empêcherait l'enregistrement, puisque le serveur ne pourrait plus lire le flux.
- Pas de relais TURN intégré. Un participant derrière un pare-feu qui bloque l'UDP passe par le port TCP 7881.
- La base est créée au premier démarrage, sans outil de migration. Au démarrage, l'API ajoute les colonnes apparues depuis (par exemple celles des classes virtuelles) ; une évolution plus lourde du schéma demandera d'ajouter Alembic.
- Classes virtuelles : pas encore d'ateliers en sous-groupes.
