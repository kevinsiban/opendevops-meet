#!/usr/bin/env bash
# Installation d'OpenDevOps Meet avec Docker sur Debian 12.
# Installe Docker Engine et le plugin Compose depuis le dépôt officiel de Docker s'ils
# sont absents, prépare le fichier .env pour la production, puis démarre l'application.
#
# Usage, depuis le dossier meet copié sur le serveur :
#   cp deploy/install.conf.example deploy/install.conf   # puis adaptez-le
#   sudo bash deploy/docker/install.sh
#
# Relancer le script met à jour et redémarre ; le .env existant (et ses clés) est conservé,
# complété au besoin des nouveaux réglages de production (file d'envoi Redis, worker).
set -euo pipefail

ICI=$(cd "$(dirname "$0")" && pwd)
RACINE=$(cd "$ICI/../.." && pwd)
CONF="$RACINE/deploy/install.conf"

die() { echo "Erreur : $*" >&2; exit 1; }
etape() { echo; echo "==> $*"; }

[ "$(id -u)" -eq 0 ] || die "lancez le script avec sudo."
[ -f "$CONF" ] || die "créez $CONF à partir de deploy/install.conf.example."
# shellcheck source=/dev/null
. "$CONF"
: "${DOMAINE:?DOMAINE manquant dans install.conf}"
PORT=${PORT:-443}
LIVEKIT_TCP_PORT=${LIVEKIT_TCP_PORT:-7881}
LIVEKIT_UDP_PORT=${LIVEKIT_UDP_PORT:-7882}
ENREGISTREMENT=${ENREGISTREMENT:-oui}

# Adresse IP publique annoncée par LiveKit : détectée si install.conf ne la donne pas
if [ -z "${IP_PUBLIQUE:-}" ]; then
  IP_PUBLIQUE=$(curl -4 -fsS --max-time 10 https://ifconfig.me 2>/dev/null || true)
  [ -n "$IP_PUBLIQUE" ] || die "IP_PUBLIQUE vide dans install.conf et détection impossible : renseignez-la."
  echo "Adresse IP publique détectée : $IP_PUBLIQUE"
fi

if [ "$PORT" = "443" ]; then SITE="$DOMAINE"; URL="https://$DOMAINE"; else SITE="$DOMAINE:$PORT"; URL="https://$DOMAINE:$PORT"; fi

etape "Docker"
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  echo "Docker et Compose sont déjà installés : $(docker --version)"
else
  . /etc/os-release
  [ "${ID:-}" = "debian" ] || die "installation automatique de Docker prévue pour Debian ; installez Docker à la main."
  echo "Installation de Docker Engine depuis le dépôt officiel de Docker ($VERSION_CODENAME)."
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -q
  apt-get install -y -q ca-certificates curl
  install -m 0755 -d /etc/apt/keyrings
  curl -fsSL https://download.docker.com/linux/debian/gpg -o /etc/apt/keyrings/docker.asc
  chmod a+r /etc/apt/keyrings/docker.asc
  echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/debian $VERSION_CODENAME stable" \
    > /etc/apt/sources.list.d/docker.list
  apt-get update -q
  apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
  systemctl enable --now docker
  docker compose version >/dev/null 2>&1 || die "le plugin Docker Compose n'est pas disponible."
  echo "Installé : $(docker --version)"
fi

etape "Fichier .env (production)"
cd "$RACINE"
if [ ! -f .env ]; then
  # clés, meet.yaml, file d'envoi Redis et service worker (COMPOSE_PROFILES=file-redis)
  sh scripts/generer-secrets.sh --production >/dev/null
  set_env() { sed -i "s#^$1=.*#$1=$2#" .env; }
  set_env MEET_PORT "$PORT"
  set_env MEET_SITE "$SITE"
  set_env MEET_PUBLIC_URL "$URL"
  set_env ACME_HTTP_PORT 80
  set_env LIVEKIT_NODE_IP "$IP_PUBLIQUE"
  set_env LIVEKIT_TCP_PORT "$LIVEKIT_TCP_PORT"
  set_env LIVEKIT_UDP_PORT "$LIVEKIT_UDP_PORT"
  chmod 0600 .env
  echo "Créé : .env (clés générées ; renseignez SMTP_PASSWORD)."
else
  echo "Conservé : .env existant (clés inchangées)"
  sh scripts/generer-secrets.sh --production   # ajoute les réglages de production absents ou vides
  if grep -q '^LIVEKIT_NODE_IP=127.0.0.1$' .env; then
    sed -i "s#^LIVEKIT_NODE_IP=.*#LIVEKIT_NODE_IP=$IP_PUBLIQUE#" .env
    echo "Corrigé : LIVEKIT_NODE_IP valait 127.0.0.1, remplacé par $IP_PUBLIQUE."
  fi
fi
sed -i "s#^public_url:.*#public_url: $URL#" config/meet.yaml

etape "Dossier des données"
install -d -o 10001 -m 0750 data   # utilisateur du conteneur api

etape "Démarrage"
if [ "$ENREGISTREMENT" = "oui" ]; then
  docker compose up -d --build
else
  docker compose up -d --build --scale egress=0
fi
docker compose ps

cat <<FIN

Installation terminée : $URL
À faire :
  1. Renseignez SMTP_PASSWORD dans $RACINE/.env et vérifiez la section smtp de config/meet.yaml,
     puis : docker compose up -d
  2. Créez l'administrateur (mot de passe demandé au clavier) :
     docker compose exec api python -m app.cli creer-admin --identifiant kevin.diomande --nom "Kevin Siban Diomandé" --email kevin.diomande@opendevops-groupe.net
  3. Pare-feu : ouvrez TCP 80 (certificat), TCP $PORT (application), TCP $LIVEKIT_TCP_PORT et UDP $LIVEKIT_UDP_PORT (média).
Journaux : docker compose logs -f
FIN
