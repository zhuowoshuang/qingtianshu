#!/usr/bin/env sh
set -eu

[ "$#" -eq 1 ] || { echo "用法: CONFIRM_ROLLBACK=ROLLBACK $0 <release-version>" >&2; exit 1; }
[ "${CONFIRM_ROLLBACK:-}" = "ROLLBACK" ] || { echo "必须设置 CONFIRM_ROLLBACK=ROLLBACK" >&2; exit 1; }

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
ENV_FILE=${ENV_FILE:-$ROOT/infra/.env.production}
COMPOSE_FILE=$ROOT/infra/docker-compose.production.yml
# shellcheck disable=SC1091
. "$ROOT/scripts/production/release-lib.sh"

TARGET_RELEASE_VERSION=${TARGET_RELEASE_VERSION:-$1}
validate_release_version "$TARGET_RELEASE_VERSION"
RELEASE_VERSION=$TARGET_RELEASE_VERSION
export RELEASE_VERSION
ENV_FILE="$ENV_FILE" RELEASE_VERSION="$RELEASE_VERSION" sh "$ROOT/scripts/production/preflight.sh"

set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a
RELEASE_VERSION=$TARGET_RELEASE_VERSION
export RELEASE_VERSION
validate_release_version "$RELEASE_VERSION"

LOCK_HELD=0
on_rollback_exit() {
  status=$?
  trap - EXIT
  if [ "$LOCK_HELD" -eq 1 ]; then release_release_lock; fi
  exit "$status"
}
trap on_rollback_exit EXIT

acquire_release_lock
LOCK_HELD=1
CURRENT_RELEASE_VERSION=$(read_current_release 2>/dev/null || true)
FROM_RELEASE_VERSION=${FAILED_RELEASE_VERSION:-$CURRENT_RELEASE_VERSION}
if [ -n "$FROM_RELEASE_VERSION" ]; then validate_release_version "$FROM_RELEASE_VERSION"; fi
if [ "$CURRENT_RELEASE_VERSION" = "$RELEASE_VERSION" ] \
  && [ "${AUTOMATIC_ROLLBACK:-0}" != "1" ] \
  && [ "${FORCE_ROLLBACK:-0}" != "1" ]; then
  echo "$RELEASE_VERSION 已是当前发布版本，无需回退"
  exit 0
fi

backend_image=${QINGSHU_BACKEND_IMAGE}:${RELEASE_VERSION}
frontend_image=${QINGSHU_FRONTEND_IMAGE}:${RELEASE_VERSION}
docker image inspect "$backend_image" >/dev/null 2>&1 || release_compose pull api
docker image inspect "$frontend_image" >/dev/null 2>&1 || release_compose pull frontend

detail=manual_rollback
if [ "${AUTOMATIC_ROLLBACK:-0}" = "1" ]; then detail=automatic_rollback; fi
record_release rolling_back "$RELEASE_VERSION" "$FROM_RELEASE_VERSION" "" "$detail" >/dev/null

# 数据库 schema 只向前演进。这里故意不启动 migrate，也不执行数据库降级或恢复。
release_compose up -d --no-build --no-deps api backtest-worker data-pipeline-scheduler frontend caddy
wait_for_application_readiness
verify_release_runtime_services
mark_current_release "$RELEASE_VERSION"
record_release rolled_back "$RELEASE_VERSION" "$FROM_RELEASE_VERSION" "" "$detail" >/dev/null

release_compose ps
echo "应用镜像已回退到 $RELEASE_VERSION；数据库保持当前向前版本"
