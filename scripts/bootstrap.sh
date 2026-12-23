#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_DIR"

load_dotenv() {
  local env_file="$1"
  local line key val
  while IFS= read -r line || [ -n "$line" ]; do
    line="${line%$'\r'}"
    case "$line" in
      ''|'#'*) continue ;;
    esac
    if [[ "$line" == *=* ]]; then
      key="${line%%=*}"
      val="${line#*=}"
      key="${key#"${key%%[![:space:]]*}"}"
      key="${key%"${key##*[![:space:]]}"}"
      if [[ "$key" =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
        if [[ "$val" == \"*\" && "$val" == *\" ]] || [[ "$val" == \'*\' && "$val" == *\' ]]; then
          val="${val:1:${#val}-2}"
        fi
        export "$key=$val"
      fi
    fi
  done < "$env_file"
}

if [ ! -f .env ]; then
  echo ">>> .env not found; creating from .example.env"
  cp .example.env .env
  chmod 600 .env
  echo "!!! Fill in all required secrets in $REPO_DIR/.env before running 'docker compose up -d'."
fi

load_dotenv .env

DATA_ROOT="${DATA_ROOT:-/srv/appdata}"
MEDIA_DIR="$DATA_ROOT/media"
BACKREST_REPOS_ROOT="${BACKREST_REPOS_ROOT:-/srv/backups}"

echo ">>> Ensuring data directories under $DATA_ROOT and $BACKREST_REPOS_ROOT ..."
DIRS=(
  "$DATA_ROOT/postgres/data"
  "$DATA_ROOT/postgres/backups"
  "$DATA_ROOT/redis"
  "$DATA_ROOT/backrest/data"
  "$DATA_ROOT/backrest/config"
  "$DATA_ROOT/backrest/cache"
  "$DATA_ROOT/backrest/tmp"
  "$DATA_ROOT/backrest/rclone"
  "$BACKREST_REPOS_ROOT"
  "$DATA_ROOT/immich/postgres"
  "$DATA_ROOT/immich/backups"
  "$DATA_ROOT/immich/model-cache"
  "$DATA_ROOT/navidrome"
  "$DATA_ROOT/qbittorrent"
  "$DATA_ROOT/new-api/data"
  "$DATA_ROOT/new-api/logs"
  "$DATA_ROOT/grafana"
  "$DATA_ROOT/prometheus"
  "$DATA_ROOT/uptime-kuma"
  "$DATA_ROOT/loki"
  "$DATA_ROOT/alloy"
  "$DATA_ROOT/promtail"
  "$DATA_ROOT/seaweedfs/master"
  "$DATA_ROOT/seaweedfs/volume"
  "$DATA_ROOT/kafka"
  "$DATA_ROOT/jenkins"
  "$DATA_ROOT/portainer"
  "$DATA_ROOT/zot"
  "$DATA_ROOT/lunatv-kvrocks"
)

for d in "${DIRS[@]}"; do
  if [ ! -d "$d" ]; then
    sudo mkdir -p "$d"
  fi
done

# OpenCloud stores signing keys and account data in these directories.
for d in "$DATA_ROOT/opencloud" "$DATA_ROOT/opencloud/config" "$DATA_ROOT/opencloud/data"; do
  if [ ! -d "$d" ]; then
    sudo install -d -m 0700 -o "${PUID:-1000}" -g "${PGID:-1000}" "$d"
  fi
done

# Keep Syncthing identity files outside the synced data tree.
for d in "$DATA_ROOT/syncthing" "$DATA_ROOT/syncthing/config" "$DATA_ROOT/syncthing/data"; do
  if [ ! -d "$d" ]; then
    sudo install -d -m 0700 -o "${PUID:-1000}" -g "${PGID:-1000}" "$d"
  fi
done

if [ ! -d "$DATA_ROOT/immich/assets" ]; then
  sudo install -d -m 0755 -o "${PUID:-1000}" -g "${PGID:-1000}" "$DATA_ROOT/immich/assets"
fi

# Only set ownership on new directories. Preserve existing permissions and ACLs.
for d in "$DATA_ROOT/jellyfin/config" "$DATA_ROOT/jellyfin/cache"; do
  if [ ! -d "$d" ]; then
    sudo install -d -m 0750 -o "${PUID:-1000}" -g "${PGID:-1000}" "$d"
  fi
done

for d in "$MEDIA_DIR" "$MEDIA_DIR"/{movies,tv,music,downloads,downloads/complete,downloads/incomplete}; do
  if [ ! -d "$d" ]; then
    sudo install -d -m 2770 -o "${PUID:-1000}" -g "${PGID:-1000}" "$d"
  fi
done

# Ensure the read-only Kiwix mount is owned by the configured application user.
if [ ! -d "$DATA_ROOT/kiwix" ]; then
  sudo install -d -m 0700 -o "${PUID:-1000}" -g "${PGID:-1000}" "$DATA_ROOT/kiwix"
fi

if [ ! -f prometheus/uptime_kuma.key ]; then
  echo ">>> Creating placeholder prometheus/uptime_kuma.key (replace with Uptime Kuma API key)"
  touch prometheus/uptime_kuma.key
  chmod 600 prometheus/uptime_kuma.key
fi

echo ">>> Host hardware/group check:"
DETECTED_IP="$(ip -4 route get 1.1.1.1 2>/dev/null | awk '{for(i=1;i<=NF;i++) if($i=="src") {print $(i+1); exit}}' || true)"
VIDEO_GID_HOST="$(getent group video 2>/dev/null | cut -d: -f3 || true)"
RENDER_GID_HOST="$(getent group render 2>/dev/null | cut -d: -f3 || true)"
DOCKER_GID_HOST="$(getent group docker 2>/dev/null | cut -d: -f3 || true)"
echo "    Detected LAN IP : ${DETECTED_IP:-unknown} (configured LAN_BIND_IP=${LAN_BIND_IP:-unset})"
echo "    Group IDs       : video=${VIDEO_GID_HOST:-n/a} render=${RENDER_GID_HOST:-n/a} docker=${DOCKER_GID_HOST:-n/a}"
if [ -e /dev/dri/renderD128 ]; then
  echo "    GPU render node : /dev/dri/renderD128 present (compose.gpu-amd.yml supported)"
else
  echo "    GPU render node : /dev/dri/renderD128 NOT found (remove compose.gpu-amd.yml from COMPOSE_FILE)"
fi

if [ "${LAN_BIND_IP:-}" = "127.0.0.1" ]; then
  echo "WARN: LAN_BIND_IP is 127.0.0.1; dual-bound services (backrest, syncthing, immich, navidrome, jellyfin, grafana) require a non-loopback LAN IP." >&2
fi

echo ">>> Validating Compose configuration ..."
docker compose config --quiet
echo ">>> Bootstrap checks passed."
