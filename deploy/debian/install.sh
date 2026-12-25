#!/usr/bin/env bash
# Installation native d'OpenDevOps Meet sur Debian 12 (sans Docker).
#
#   LiveKit   : binaire officiel, service systemd « livekit »
#   Redis     : paquet Debian, service « redis-server »
#   API       : Python (venv) + uvicorn, service « meet-api »
#   Interface : fichiers statiques servis par Caddy (paquet Debian), qui gère aussi le HTTPS
#   Egress    : conteneur Podman (pas Docker), service « meet-egress » (option)
#
# Usage, depuis le dossier meet copié sur le serveur :
#   cp deploy/install.conf.example deploy/install.conf   # puis adaptez-le
#   (cd frontend && npm ci && npm run build)    # ou copiez frontend/dist compilé sur votre poste
#   sudo bash deploy/debian/install.sh
#
# Relancer le script met à jour le code et redémarre les services ; les secrets, la
# base de données et les enregistrements existants sont conservés.
set -euo pipefail

ICI=$(cd "$(dirname "$0")" && pwd)
RACINE=$(cd "$ICI/../.." && pwd)
CONF="$RACINE/deploy/install.conf"

die() { echo "Erreur : $*" >&2; exit 1; }
etape() { echo; echo "==> $*"; }

[ "$(id -u)" -eq 0 ] || die "lancez le script avec sudo."
grep -q 'VERSION_CODENAME=bookworm' /etc/os-release || echo "Attention : ce script est prévu pour Debian 12 (bookworm)."
[ -f "$CONF" ] || die "créez $CONF à partir de deploy/install.conf.example."
# shellcheck source=/dev/null
. "$CONF"
: "${DOMAINE:?DOMAINE manquant dans install.conf}"
PORT=${PORT:-443}
LIVEKIT_TCP_PORT=${LIVEKIT_TCP_PORT:-7881}
LIVEKIT_UDP_PORT=${LIVEKIT_UDP_PORT:-7882}
ENREGISTREMENT=${ENREGISTREMENT:-oui}
EGRESS_IMAGE=${EGRESS_IMAGE:-docker.io/livekit/egress:latest}
[ -f "$RACINE/frontend/dist/index.html" ] || die "interface non compilée : lancez « npm ci && npm run build » dans frontend/ (ici ou sur votre poste, puis copiez frontend/dist)."

if [ "$PORT" = "443" ]; then SITE="$DOMAINE"; URL="https://$DOMAINE"; else SITE="$DOMAINE:$PORT"; URL="https://$DOMAINE:$PORT"; fi

APP=/opt/meet
ETC=/etc/meet
DATA=/var/lib/meet
REC=$DATA/recordings

etape "Paquets Debian"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
PAQUETS="python3 python3-venv redis-server caddy curl ca-certificates"
[ "$ENREGISTREMENT" = "oui" ] && PAQUETS="$PAQUETS podman"
# shellcheck disable=SC2086
apt-get install -y -q $PAQUETS

etape "LiveKit (binaire officiel)"
if ! command -v livekit-server >/dev/null 2>&1; then
  curl -sSL https://get.livekit.io | bash
fi
command -v livekit-server >/dev/null 2>&1 || die "livekit-server introuvable après installation."
LIVEKIT_BIN=$(command -v livekit-server)

etape "Compte de service et dossiers"
id meet >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin meet
install -d -o root -g meet -m 0750 "$ETC"
install -d -o meet -g meet -m 0750 "$DATA"
install -d -o meet -g meet -m 0777 "$REC"   # écrit par le conteneur egress, lu et purgé par l'API

etape "Secrets (générés une seule fois, jamais affichés)"
hex() { od -An -N"$1" -tx1 /dev/urandom | tr -d ' \n'; }
if [ ! -f "$ETC/meet.env" ]; then
  umask 077
  {
    echo "MEET_SECRET_KEY=$(hex 32)"
    echo "LIVEKIT_API_KEY=API$(hex 6)"
    echo "LIVEKIT_API_SECRET=$(hex 32)"
    echo "SMTP_PASSWORD="
  } > "$ETC/meet.env"
  umask 022
  echo "Créé : $ETC/meet.env (renseignez SMTP_PASSWORD)."
fi
chown root:meet "$ETC/meet.env"; chmod 0640 "$ETC/meet.env"
# lecture des clés pour écrire les configurations LiveKit et egress
LK_KEY=$(grep '^LIVEKIT_API_KEY=' "$ETC/meet.env" | cut -d= -f2-)
LK_SECRET=$(grep '^LIVEKIT_API_SECRET=' "$ETC/meet.env" | cut -d= -f2-)

etape "Configuration de l'application"
if [ ! -f "$ETC/meet.yaml" ]; then
  sed "s#^public_url:.*#public_url: $URL#" "$RACINE/config/meet.yaml" > "$ETC/meet.yaml"
  echo "Créé : $ETC/meet.yaml (vérifiez la section smtp)."
else
  echo "Conservé : $ETC/meet.yaml"
fi
chown root:meet "$ETC/meet.yaml"; chmod 0640 "$ETC/meet.yaml"

etape "Configuration LiveKit"
umask 077
{
  echo "port: 7880"
  echo "bind_addresses: [\"127.0.0.1\"]"
  echo "log_level: info"
  echo "rtc:"
  echo "  tcp_port: $LIVEKIT_TCP_PORT"
  echo "  udp_port: $LIVEKIT_UDP_PORT"
  if [ -n "${IP_PUBLIQUE:-}" ]; then
    echo "  use_external_ip: false"
    echo "  node_ip: $IP_PUBLIQUE"
  else
    echo "  use_external_ip: true"
  fi
  # annonce aussi l'adresse interne : le service d'enregistrement, sur la même machine, s'y connecte
  echo "  advertise_internal_ip: true"
  echo "redis:"
  echo "  address: 127.0.0.1:6379"
  echo "keys:"
  echo "  $LK_KEY: $LK_SECRET"
  echo "webhook:"
  echo "  api_key: $LK_KEY"
  echo "  urls:"
  echo "    - http://127.0.0.1:8000/api/livekit/webhook"
  echo "room:"
  echo "  empty_timeout: 300"
  echo "  departure_timeout: 30"
} > "$ETC/livekit.yaml"
umask 022
chown root:meet "$ETC/livekit.yaml"; chmod 0640 "$ETC/livekit.yaml"

etape "Code de l'API et interface"
install -d -m 0755 "$APP"
rm -rf "$APP/backend.new" "$APP/www.new"
cp -R "$RACINE/backend" "$APP/backend.new"
rm -rf "$APP/backend.new/tests" "$APP/backend.new/data"
find "$APP/backend.new" -name __pycache__ -type d -prune -exec rm -rf {} +
cp -R "$RACINE/frontend/dist" "$APP/www.new"
rm -rf "$APP/backend" "$APP/www"
mv "$APP/backend.new" "$APP/backend"
mv "$APP/www.new" "$APP/www"
[ -d "$APP/venv" ] || python3 -m venv "$APP/venv"
"$APP/venv/bin/pip" install -q --upgrade pip
"$APP/venv/bin/pip" install -q -r "$APP/backend/requirements.txt"
chmod -R a+rX "$APP"

etape "Services systemd"
cat > /etc/systemd/system/livekit.service <<UNIT
[Unit]
Description=LiveKit (serveur média d'OpenDevOps Meet)
After=network-online.target redis-server.service
Wants=network-online.target redis-server.service

[Service]
User=meet
Group=meet
ExecStart=$LIVEKIT_BIN --config $ETC/livekit.yaml
Restart=on-failure
LimitNOFILE=500000
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
UNIT

cat > /etc/systemd/system/meet-api.service <<UNIT
[Unit]
Description=OpenDevOps Meet (API)
After=network-online.target livekit.service
Wants=livekit.service

[Service]
User=meet
Group=meet
WorkingDirectory=$APP/backend
EnvironmentFile=$ETC/meet.env
Environment=MEET_CONFIG=$ETC/meet.yaml
Environment=MEET_DATA_DIR=$DATA
Environment=MEET_RECORDINGS_DIR=$REC
Environment=LIVEKIT_URL=http://127.0.0.1:7880
Environment=LIVEKIT_TCP_PORT=$LIVEKIT_TCP_PORT
Environment=LIVEKIT_UDP_PORT=$LIVEKIT_UDP_PORT
ExecStart=$APP/venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --proxy-headers
Restart=on-failure
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true
ReadWritePaths=$DATA

[Install]
WantedBy=multi-user.target
UNIT

if [ "$ENREGISTREMENT" = "oui" ]; then
  # Configuration egress passée en variable d'environnement (YAML sur une ligne), dans un
  # fichier lisible par root seul : podman le lit, le conteneur ne voit que la variable.
  umask 077
  printf 'EGRESS_CONFIG_BODY={api_key: %s, api_secret: %s, ws_url: "ws://127.0.0.1:7880", redis: {address: "127.0.0.1:6379"}, logging: {level: info}, session_limits: {file_output_max_duration: 4h}}\n' \
    "$LK_KEY" "$LK_SECRET" > "$ETC/egress.env"
  umask 022
  chown root:root "$ETC/egress.env"; chmod 0600 "$ETC/egress.env"
  rm -f "$ETC/egress.yaml"
  cat > /etc/systemd/system/meet-egress.service <<UNIT
[Unit]
Description=OpenDevOps Meet (enregistrement LiveKit egress, conteneur Podman)
After=network-online.target livekit.service redis-server.service
Wants=livekit.service

[Service]
ExecStartPre=-/usr/bin/podman rm -f meet-egress
ExecStart=/usr/bin/podman run --rm --name meet-egress --network host \\
  --env-file $ETC/egress.env \\
  -v $REC:/out \\
  $EGRESS_IMAGE
ExecStop=/usr/bin/podman stop -t 30 meet-egress
Restart=on-failure
TimeoutStartSec=600

[Install]
WantedBy=multi-user.target
UNIT
  podman pull "$EGRESS_IMAGE"
fi

etape "Caddy (interface et HTTPS)"
cat > /etc/caddy/Caddyfile <<CADDY
# Généré par deploy/debian/install.sh (OpenDevOps Meet)
$SITE {
	encode gzip
	handle /api/* {
		reverse_proxy 127.0.0.1:8000
	}
	handle /rtc* {
		reverse_proxy 127.0.0.1:7880
	}
	handle {
		root * $APP/www
		try_files {path} /index.html
		file_server
	}
	header {
		X-Content-Type-Options nosniff
		Referrer-Policy strict-origin-when-cross-origin
		Permissions-Policy "camera=(self), microphone=(self), display-capture=(self)"
	}
}
CADDY
caddy validate --config /etc/caddy/Caddyfile --adapter caddyfile >/dev/null

etape "Outil d'administration"
cat > /usr/local/bin/meet-admin <<'ADMIN'
#!/usr/bin/env bash
# Commandes d'exploitation d'OpenDevOps Meet. Exemple :
#   sudo meet-admin creer-admin --identifiant kevin.diomande --nom "Kevin Siban Diomandé" --email kevin.diomande@opendevops-groupe.net
set -euo pipefail
set -a; . /etc/meet/meet.env; set +a
export MEET_CONFIG=/etc/meet/meet.yaml MEET_DATA_DIR=/var/lib/meet MEET_RECORDINGS_DIR=/var/lib/meet/recordings
cd /opt/meet/backend
exec runuser -u meet --preserve-environment -- /opt/meet/venv/bin/python -m app.cli "$@"
ADMIN
chmod 0755 /usr/local/bin/meet-admin

etape "Démarrage"
systemctl daemon-reload
systemctl enable --now redis-server
systemctl enable livekit meet-api caddy
systemctl restart livekit meet-api caddy
if [ "$ENREGISTREMENT" = "oui" ]; then systemctl enable meet-egress; systemctl restart meet-egress; fi
sleep 3
for s in redis-server livekit meet-api caddy $( [ "$ENREGISTREMENT" = "oui" ] && echo meet-egress ); do
  printf '  %-14s %s\n' "$s" "$(systemctl is-active "$s" || true)"
done

cat <<FIN

Installation terminée : $URL
À faire :
  1. Renseignez SMTP_PASSWORD dans $ETC/meet.env et vérifiez la section smtp de $ETC/meet.yaml,
     puis : sudo systemctl restart meet-api
  2. Créez l'administrateur (mot de passe demandé au clavier) :
     sudo meet-admin creer-admin --identifiant kevin.diomande --nom "Kevin Siban Diomandé" --email kevin.diomande@opendevops-groupe.net
  3. Pare-feu : ouvrez TCP 80 (certificat), TCP $PORT (application), TCP $LIVEKIT_TCP_PORT et UDP $LIVEKIT_UDP_PORT (média).
Journaux : journalctl -u meet-api -u livekit -u meet-egress -u caddy -f
FIN
