#!/bin/sh
# Crée le fichier .env à partir de .env.example, avec des clés aléatoires (Linux, macOS).
#
# Usage, depuis le dossier meet :
#   sh scripts/generer-secrets.sh                 essai local (meet.local.yaml, sans Redis)
#   sh scripts/generer-secrets.sh --production    serveur de production : meet.yaml,
#                                                 file d'envoi Redis et service worker
#
# Le .env n'est pas dans GitHub (.gitignore) : sur un nouveau serveur, ce script le recrée.
# Un .env existant n'est jamais écrasé et ses clés ne changent pas. Avec --production,
# seules les variables de production absentes ou vides y sont ajoutées.
# Aucune clé n'est affichée.
set -eu
racine=$(cd "$(dirname "$0")/.." && pwd)
modele="$racine/.env.example"
cible="$racine/.env"

production=non
for arg in "$@"; do
  case "$arg" in
    --production) production=oui ;;
    -h|--help) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) echo "Option inconnue : $arg (voir --help)" >&2; exit 2 ;;
  esac
done

# Réglages de production (sans secret) : configuration de production et file d'envoi Redis
REGLAGES_PRODUCTION="MEET_CONFIG_FILE=meet.yaml
MEET_REDIS_URL=redis://redis:6379/1
COMPOSE_PROFILES=file-redis"

# Donne une valeur à une variable absente ou vide ; une valeur déjà renseignée est gardée.
completer() {
  cle=${1%%=*}
  valeur=${1#*=}
  if grep -q "^$cle=." "$cible"; then
    [ "$cle" = MEET_CONFIG_FILE ] && grep -q "^$cle=meet.local.yaml$" "$cible" || return 0
  fi
  if grep -q "^$cle=" "$cible"; then
    sed -i.bak "s#^$cle=.*#$cle=$valeur#" "$cible" && rm -f "$cible.bak"
  else
    [ -z "$(tail -c1 "$cible")" ] || echo >> "$cible"
    echo "$cle=$valeur" >> "$cible"
  fi
  echo "Réglé : $cle"
}

if [ -e "$cible" ]; then
  if [ "$production" = oui ]; then
    echo ".env existe déjà : clés conservées, réglages de production complétés."
    echo "$REGLAGES_PRODUCTION" | while read -r ligne; do completer "$ligne"; done
  else
    echo ".env existe déjà : rien n'a été modifié."
  fi
  exit 0
fi

[ -f "$modele" ] || { echo "Modèle introuvable : $modele" >&2; exit 1; }
hex() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }
umask 077
sed -e "s/^MEET_SECRET_KEY=.*/MEET_SECRET_KEY=$(hex 32)/" \
    -e "s/^LIVEKIT_API_KEY=.*/LIVEKIT_API_KEY=API$(hex 6)/" \
    -e "s/^LIVEKIT_API_SECRET=.*/LIVEKIT_API_SECRET=$(hex 32)/" \
    "$modele" > "$cible"
if [ "$production" = oui ]; then
  echo "$REGLAGES_PRODUCTION" | while read -r ligne; do completer "$ligne"; done >/dev/null
  echo ".env créé pour la production avec de nouvelles clés (meet.yaml, file d'envoi Redis et worker)."
  echo "À renseigner : SMTP_PASSWORD, et la partie Production (MEET_PORT, MEET_SITE, MEET_PUBLIC_URL, LIVEKIT_NODE_IP)."
else
  echo ".env créé avec de nouvelles clés (réglé pour un essai local : adaptez la partie Production)."
fi
