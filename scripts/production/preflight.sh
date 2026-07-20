#!/usr/bin/env sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
ENV_FILE=${ENV_FILE:-$ROOT/infra/.env.production}
COMPOSE_FILE=$ROOT/infra/docker-compose.production.yml
# shellcheck disable=SC1091
. "$ROOT/scripts/production/release-lib.sh"

command -v docker >/dev/null 2>&1 || { echo "缺少 Docker Engine" >&2; exit 1; }
docker compose version >/dev/null 2>&1 || { echo "缺少 Docker Compose v2" >&2; exit 1; }
[ -f "$ENV_FILE" ] || { echo "缺少 $ENV_FILE，请从 .env.production.example 生成" >&2; exit 1; }

REQUESTED_RELEASE_VERSION=${RELEASE_VERSION:-}
set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a
if [ -n "$REQUESTED_RELEASE_VERSION" ]; then RELEASE_VERSION=$REQUESTED_RELEASE_VERSION; export RELEASE_VERSION; fi

validate_release_version "${RELEASE_VERSION:-}"
case ${QINGSHU_BACKEND_IMAGE:-} in ""|*example.com*) echo "QINGSHU_BACKEND_IMAGE 必须指向真实镜像仓库" >&2; exit 1;; esac
case ${QINGSHU_FRONTEND_IMAGE:-} in ""|*example.com*) echo "QINGSHU_FRONTEND_IMAGE 必须指向真实镜像仓库" >&2; exit 1;; esac
validate_image_repository "$QINGSHU_BACKEND_IMAGE"
validate_image_repository "$QINGSHU_FRONTEND_IMAGE"

case ${PUBLIC_DOMAIN:-} in ""|*example.com*|localhost|127.0.0.1) echo "PUBLIC_DOMAIN 必须是真实公网域名" >&2; exit 1;; esac
case ${ACME_EMAIL:-} in *@*) :;; *) echo "ACME_EMAIL 无效" >&2; exit 1;; esac
for name in POSTGRES_DB POSTGRES_USER POSTGRES_PASSWORD REDIS_PASSWORD JWT_SECRET_KEY; do
  eval "value=\${$name:-}"
  [ -n "$value" ] || { echo "$name 不能为空" >&2; exit 1; }
  case "$value" in
    replace_with_*|change_me*|changeme*|placeholder*)
      echo "$name 仍是 placeholder 占位值" >&2
      exit 1
      ;;
  esac
done
echo "$POSTGRES_PASSWORD" | grep -Eq '^[A-Za-z0-9_-]{32,}$' || { echo "POSTGRES_PASSWORD 至少32位且仅使用URL安全字符" >&2; exit 1; }
[ "${#REDIS_PASSWORD}" -ge 32 ] || { echo "REDIS_PASSWORD 至少32位" >&2; exit 1; }
[ "${#JWT_SECRET_KEY}" -ge 64 ] || { echo "JWT_SECRET_KEY 至少64位" >&2; exit 1; }

RESOLVED_BACKUP_DIR=$(resolve_backup_dir)
mkdir -p "$RESOLVED_BACKUP_DIR" "$ROOT/infra/migration-evidence"
command -v sha256sum >/dev/null 2>&1 || { echo "缺少 sha256sum" >&2; exit 1; }
docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" config --quiet
echo "生产配置预检通过：$PUBLIC_DOMAIN，发布号：$RELEASE_VERSION"
