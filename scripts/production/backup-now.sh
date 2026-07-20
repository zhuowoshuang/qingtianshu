#!/usr/bin/env sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
ENV_FILE=${ENV_FILE:-$ROOT/infra/.env.production}
COMPOSE_FILE=$ROOT/infra/docker-compose.production.yml
# shellcheck disable=SC1091
. "$ROOT/scripts/production/release-lib.sh"

ENV_FILE="$ENV_FILE" sh "$ROOT/scripts/production/preflight.sh"
set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a

BACKUP_DIR=$(resolve_backup_dir)
mkdir -p "$BACKUP_DIR"
BACKUP_DIR=$(CDPATH= cd -- "$BACKUP_DIR" && pwd)
stamp=$(date +%Y%m%d_%H%M%S)
tmp="$BACKUP_DIR/qingshu_${stamp}.dump.tmp"
final="$BACKUP_DIR/qingshu_${stamp}.dump"

cleanup() {
  rm -f "$tmp"
}
trap cleanup EXIT INT TERM

docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T postgres \
  pg_dump --format=custom --no-owner --no-acl -U "$POSTGRES_USER" -d "$POSTGRES_DB" > "$tmp"
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" exec -T postgres \
  pg_restore --list < "$tmp" >/dev/null
mv "$tmp" "$final"
(cd "$BACKUP_DIR" && sha256sum "$(basename "$final")" > "$(basename "$final").sha256")
trap - EXIT INT TERM

if [ -n "${BACKUP_RESULT_FILE:-}" ]; then
  result_tmp=$BACKUP_RESULT_FILE.tmp.$$
  umask 077
  printf '%s\n' "$final" > "$result_tmp"
  mv "$result_tmp" "$BACKUP_RESULT_FILE"
fi
echo "备份已生成并通过目录校验：$final"
