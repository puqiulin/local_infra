#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$REPO_DIR/.env"

if [ ! -f "$ENV_FILE" ]; then
  echo "ERROR: $ENV_FILE not found" >&2
  exit 1
fi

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

load_dotenv "$ENV_FILE"

DATA_ROOT="${DATA_ROOT:-/srv/appdata}"
export RESTIC_REPOSITORY="${RESTIC_REPOSITORY:-/srv/backups/restic}"
export RESTIC_PASSWORD="${RESTIC_PASSWORD:?RESTIC_PASSWORD must be set in .env}"

BACKUP_INCLUDE_TELEMETRY="${BACKUP_INCLUDE_TELEMETRY:-false}"

mkdir -p "$DATA_ROOT/postgres/backups" "$DATA_ROOT/immich/backups"

if [[ "$RESTIC_REPOSITORY" == /* ]]; then
  mkdir -p "$RESTIC_REPOSITORY"
fi

if ! restic snapshots >/dev/null 2>&1; then
  echo ">>> Initializing restic repository at $RESTIC_REPOSITORY ..."
  restic init
fi

# 1. Logical PostgreSQL dump (consistent even while running)
if docker ps --format '{{.Names}}' | grep -qx 'postgres'; then
  echo ">>> Dumping PostgreSQL (pg_dumpall) ..."
  PG_DUMP_TMP="$DATA_ROOT/postgres/backups/.pg_dumpall_latest.sql.tmp"
  PG_DUMP_DST="$DATA_ROOT/postgres/backups/pg_dumpall_latest.sql"
  docker exec postgres pg_dumpall -U "${POSTGRES_USER:-app}" > "$PG_DUMP_TMP"
  chmod 600 "$PG_DUMP_TMP"
  mv -f "$PG_DUMP_TMP" "$PG_DUMP_DST"
else
  echo "WARN: postgres container not running; skipping live pg_dumpall" >&2
fi

if docker ps --format '{{.Names}}' | grep -qx 'immich_postgres'; then
  echo ">>> Dumping Immich PostgreSQL (pg_dumpall) ..."
  IMMICH_DUMP_TMP="$DATA_ROOT/immich/backups/.pg_dumpall_latest.sql.tmp"
  IMMICH_DUMP_DST="$DATA_ROOT/immich/backups/pg_dumpall_latest.sql"
  docker exec immich_postgres pg_dumpall --clean --if-exists -U "${IMMICH_DB_USERNAME:-postgres}" > "$IMMICH_DUMP_TMP"
  chmod 600 "$IMMICH_DUMP_TMP"
  mv -f "$IMMICH_DUMP_TMP" "$IMMICH_DUMP_DST"
fi

# 2. Trigger non-blocking Redis snapshot if running
if docker ps --format '{{.Names}}' | grep -qx 'redis' && [ -n "${REDIS_PASSWORD:-}" ]; then
  docker exec -e REDISCLI_AUTH="$REDIS_PASSWORD" redis redis-cli BGSAVE >/dev/null 2>&1 || true
fi

# 3. Build restic exclusion list
EXCLUDES=(
  "--exclude=$DATA_ROOT/postgres/data"
  "--exclude=$DATA_ROOT/immich/postgres"
  "--exclude=$DATA_ROOT/immich/model-cache"
  "--exclude=$DATA_ROOT/backrest/cache"
  "--exclude=$DATA_ROOT/backrest/tmp"
  "--exclude=$DATA_ROOT/jellyfin/cache"
  "--exclude=$DATA_ROOT/navidrome/cache"
  # Include synced data, device identity and index-v2. The lock is process-local.
  "--exclude=$DATA_ROOT/syncthing/config/syncthing.lock"
  "--exclude=*.tmp"
)

if [ "$BACKUP_INCLUDE_TELEMETRY" != "true" ]; then
  EXCLUDES+=("--exclude=$DATA_ROOT/prometheus")
  EXCLUDES+=("--exclude=$DATA_ROOT/loki")
fi

# Exclude exact verified public editions only while the updater is enabled.
# Missing metadata, a failed timer run or any helper error keeps the files.
KIWIX_TIMER=kiwix-update.timer
if systemctl is-enabled --quiet "$KIWIX_TIMER" && systemctl is-active --quiet "$KIWIX_TIMER" &&
   [[ "$(systemctl show kiwix-update.service -p Result --value)" == success ]]; then
  if public_paths=$(timeout 180s /usr/bin/python3 -IB "$REPO_DIR/scripts/kiwix-update.py" --backup-excludes); then
    while IFS= read -r archive; do
      if [[ -n "$archive" && "$archive" == "$DATA_ROOT/kiwix/"*.zim && -f "$archive" ]]; then
        EXCLUDES+=("--exclude=$archive")
      fi
    done <<< "$public_paths"
  else
    echo "WARN: Kiwix verification failed. Including all ZIM files." >&2
  fi
fi

# 4. Run deduplicated encrypted backup
echo ">>> Running restic backup ..."
BACKUP_PATHS=(
  "$DATA_ROOT"
  "$REPO_DIR/.env"
  "$REPO_DIR/kiwix/subscriptions.yml"
  "$REPO_DIR/scripts/kiwix-update.py"
  "$REPO_DIR/scripts/kiwix-update.service"
  "$REPO_DIR/scripts/kiwix-update.timer"
  "$REPO_DIR/prometheus/uptime_kuma.key"
  "$REPO_DIR/homepage/config"
  "$REPO_DIR/grafana/provisioning"
  "$REPO_DIR/alloy/config.alloy"
  "$REPO_DIR/loki/loki-config.yml"
  "$REPO_DIR/prometheus/prometheus.yml"
  "$REPO_DIR/zot/config.json"
)

EXISTING_PATHS=()
for p in "${BACKUP_PATHS[@]}"; do
  if [ -e "$p" ]; then
    EXISTING_PATHS+=("$p")
  fi
done

restic backup \
  --tag local-infra \
  --host "${NODE_NAME:-$(hostname)}" \
  "${EXCLUDES[@]}" \
  "${EXISTING_PATHS[@]}"

# 5. Apply retention policy
echo ">>> Pruning old snapshots ..."
restic forget \
  --tag local-infra \
  --keep-daily 7 \
  --keep-weekly 4 \
  --keep-monthly 6 \
  --prune

echo ">>> Backup complete."
