#!/bin/sh
# Crée le fichier .env avec des clés aléatoires (Linux, macOS).
# Usage, depuis le dossier meet :  sh scripts/generer-secrets.sh
# Le fichier .env existant n'est jamais écrasé. Aucune clé n'est affichée.
set -eu
racine=$(cd "$(dirname "$0")/.." && pwd)
cible="$racine/.env"
if [ -e "$cible" ]; then
  echo ".env existe déjà : rien n'a été modifié."
  exit 0
fi
hex() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }
umask 077
sed -e "s/^MEET_SECRET_KEY=.*/MEET_SECRET_KEY=$(hex 32)/" \
    -e "s/^LIVEKIT_API_KEY=.*/LIVEKIT_API_KEY=API$(hex 6)/" \
    -e "s/^LIVEKIT_API_SECRET=.*/LIVEKIT_API_SECRET=$(hex 32)/" \
    "$racine/.env.example" > "$cible"
echo ".env créé avec de nouvelles clés (réglé pour un essai local : adaptez la partie Production)."
