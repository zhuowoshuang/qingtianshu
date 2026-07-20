#!/usr/bin/env sh
set -eu
[ "$#" -eq 1 ] || { echo "用法: CONFIRM_RESTORE=RESTORE $0 <backup.dump>" >&2; exit 1; }
[ "${CONFIRM_RESTORE:-}" = "RESTORE" ] || { echo "必须设置 CONFIRM_RESTORE=RESTORE" >&2; exit 1; }
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
ENV_FILE=${ENV_FILE:-$ROOT/infra/.env.production}
COMPOSE_FILE=$ROOT/infra/docker-compose.production.yml
# shellcheck disable=SC1091
. "$ROOT/scripts/production/release-lib.sh"
BACKUP=$(realpath "$1")
[ -f "$BACKUP" ] || { echo "备份文件不存在" >&2; exit 1; }
CHECKSUM="$BACKUP.sha256"
if [ -f "$CHECKSUM" ]; then
  (cd "$(dirname "$BACKUP")" && sha256sum -c "$(basename "$CHECKSUM")")
elif [ "${ALLOW_UNHASHED_BACKUP:-0}" != "1" ]; then
  echo "缺少 $CHECKSUM；如确需恢复旧备份，显式设置 ALLOW_UNHASHED_BACKUP=1" >&2
  exit 1
fi
set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a

ENV_FILE="$ENV_FILE" sh "$ROOT/scripts/production/preflight.sh"

RESTORE_RUNTIME_STOPPED=0
RESTORE_RESTARTED=0
on_restore_exit() {
  status=$?
  trap - EXIT
  if [ "$status" -ne 0 ]; then
    if [ "$RESTORE_RUNTIME_STOPPED" -eq 1 ]; then
      echo "Restore failed before runtime restart completed; do not assume api, backtest-worker, or data-pipeline-scheduler are running." >&2
    elif [ "$RESTORE_RESTARTED" -eq 1 ]; then
      echo "Restore restarted runtime services but readiness did not complete; keep public traffic closed until /api/ready passes." >&2
    fi
    release_compose ps >&2 || true
    echo "Automatic log output is disabled to avoid exposing secrets. Inspect logs only from a restricted operator session." >&2
  fi
  exit "$status"
}
trap on_restore_exit EXIT

release_compose exec -T postgres pg_restore --list < "$BACKUP" >/dev/null
release_compose stop caddy api backtest-worker data-pipeline-scheduler frontend postgres-backup
RESTORE_RUNTIME_STOPPED=1
cat "$BACKUP" | release_compose exec -T postgres pg_restore --clean --if-exists --no-owner --no-acl -U "$POSTGRES_USER" -d "$POSTGRES_DB"
release_compose run --rm migrate
release_compose up -d api backtest-worker data-pipeline-scheduler frontend postgres-backup caddy
RESTORE_RUNTIME_STOPPED=0
RESTORE_RESTARTED=1
wait_for_release_runtime_readiness
echo "恢复完成，请检查 /api/ready 后再恢复公网流量。"
