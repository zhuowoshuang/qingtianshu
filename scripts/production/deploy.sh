#!/usr/bin/env sh
set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
ENV_FILE=${ENV_FILE:-$ROOT/infra/.env.production}
COMPOSE_FILE=$ROOT/infra/docker-compose.production.yml
# shellcheck disable=SC1091
. "$ROOT/scripts/production/release-lib.sh"

ENV_FILE="$ENV_FILE" sh "$ROOT/scripts/production/preflight.sh"
REQUESTED_RELEASE_VERSION=${RELEASE_VERSION:-}
set -a
# shellcheck disable=SC1090
. "$ENV_FILE"
set +a
if [ -n "$REQUESTED_RELEASE_VERSION" ]; then RELEASE_VERSION=$REQUESTED_RELEASE_VERSION; fi
export RELEASE_VERSION
validate_release_version "$RELEASE_VERSION"

LOCK_HELD=0
ROLLBACK_ARMED=0
DEPLOY_SUCCEEDED=0
DEPLOY_TRACKING_STARTED=0
MUTATION_STARTED=0
PREVIOUS_RELEASE_VERSION=
BACKUP_PATH=

on_deploy_exit() {
  status=$?
  trap - EXIT
  if [ "$status" -ne 0 ] && [ "$DEPLOY_SUCCEEDED" -eq 0 ]; then
    if [ "$DEPLOY_TRACKING_STARTED" -eq 1 ]; then
      record_release failed "$RELEASE_VERSION" "$PREVIOUS_RELEASE_VERSION" "$BACKUP_PATH" deployment_failed >/dev/null 2>&1 || true
    fi
    if [ "$LOCK_HELD" -eq 1 ]; then release_release_lock; LOCK_HELD=0; fi
    if [ "$ROLLBACK_ARMED" -eq 1 ] && [ -n "$PREVIOUS_RELEASE_VERSION" ]; then
      echo "部署失败，开始回退应用镜像到 $PREVIOUS_RELEASE_VERSION" >&2
      CONFIRM_ROLLBACK=ROLLBACK AUTOMATIC_ROLLBACK=1 TARGET_RELEASE_VERSION="$PREVIOUS_RELEASE_VERSION" FAILED_RELEASE_VERSION="$RELEASE_VERSION" ENV_FILE="$ENV_FILE" \
        sh "$ROOT/scripts/production/rollback-release.sh" "$PREVIOUS_RELEASE_VERSION" || {
          echo "自动回退失败，需要人工处置；数据库不会自动降级或恢复" >&2
        }
    elif [ "$MUTATION_STARTED" -eq 1 ]; then
      echo "部署失败且没有可用上一发布版本，需要人工处置" >&2
    else
      echo "部署在修改运行服务或数据库前终止" >&2
    fi
  fi
  if [ "$LOCK_HELD" -eq 1 ]; then release_release_lock; fi
  exit "$status"
}
trap on_deploy_exit EXIT

acquire_release_lock
LOCK_HELD=1
if PREVIOUS_RELEASE_VERSION=$(read_current_release 2>/dev/null); then
  [ "$PREVIOUS_RELEASE_VERSION" != "$RELEASE_VERSION" ] || {
    echo "RELEASE_VERSION=$RELEASE_VERSION 已是当前版本，拒绝重复部署" >&2
    exit 1
  }
elif [ "${INITIAL_RELEASE:-0}" != "1" ]; then
  echo "未找到当前发布记录。首次部署必须显式设置 INITIAL_RELEASE=1" >&2
  exit 1
fi

record_release deploying "$RELEASE_VERSION" "$PREVIOUS_RELEASE_VERSION" "" deployment_started >/dev/null
DEPLOY_TRACKING_STARTED=1

release_compose pull postgres redis caddy postgres-backup
release_compose build api frontend
docker image inspect "${QINGSHU_BACKEND_IMAGE}:${RELEASE_VERSION}" >/dev/null
docker image inspect "${QINGSHU_FRONTEND_IMAGE}:${RELEASE_VERSION}" >/dev/null

if [ -n "$PREVIOUS_RELEASE_VERSION" ]; then
  backup_result=$(mktemp)
  rm -f "$backup_result"
  BACKUP_RESULT_FILE="$backup_result" ENV_FILE="$ENV_FILE" RELEASE_VERSION="$RELEASE_VERSION" \
    sh "$ROOT/scripts/production/backup-now.sh"
  [ -s "$backup_result" ] || { echo "发布前备份没有返回结果路径" >&2; exit 1; }
  BACKUP_PATH=$(sed -n '1p' "$backup_result")
  rm -f "$backup_result"
  [ -f "$BACKUP_PATH" ] && [ -f "$BACKUP_PATH.sha256" ] || { echo "发布前备份或校验文件不存在" >&2; exit 1; }
  ROLLBACK_ARMED=1
fi

release_compose up -d postgres redis
MUTATION_STARTED=1
release_compose run --rm migrate

if [ "${IMPORT_SQLITE:-0}" = "1" ]; then
  [ -z "$PREVIOUS_RELEASE_VERSION" ] || { echo "SQLite 导入只允许首次发布" >&2; exit 1; }
  : "${INITIAL_ADMIN_USER_ID:?IMPORT_SQLITE=1 requires transient INITIAL_ADMIN_USER_ID}"
  : "${INITIAL_ADMIN_PHONE:?IMPORT_SQLITE=1 requires transient INITIAL_ADMIN_PHONE}"
  : "${INITIAL_ADMIN_PASSWORD:?IMPORT_SQLITE=1 requires transient INITIAL_ADMIN_PASSWORD}"
  echo "开始把只读 SQLite 快照迁移到新 PostgreSQL 数据库"
  release_compose --profile tools run --rm sqlite-import
  release_compose run --rm migrate
  release_compose run --rm \
    -e INITIAL_ADMIN_USER_ID \
    -e INITIAL_ADMIN_PHONE \
    -e INITIAL_ADMIN_PASSWORD \
    -e INITIAL_ADMIN_DISPLAY_NAME \
    api python -m app.commands.provision_admin
elif [ "${PROVISION_INITIAL_ADMIN:-0}" = "1" ]; then
  [ -z "$PREVIOUS_RELEASE_VERSION" ] || { echo "初始管理员只允许首次发布时创建" >&2; exit 1; }
  : "${INITIAL_ADMIN_USER_ID:?PROVISION_INITIAL_ADMIN=1 requires INITIAL_ADMIN_USER_ID}"
  : "${INITIAL_ADMIN_PHONE:?PROVISION_INITIAL_ADMIN=1 requires INITIAL_ADMIN_PHONE}"
  : "${INITIAL_ADMIN_PASSWORD:?PROVISION_INITIAL_ADMIN=1 requires INITIAL_ADMIN_PASSWORD}"
  release_compose run --rm \
    -e INITIAL_ADMIN_USER_ID \
    -e INITIAL_ADMIN_PHONE \
    -e INITIAL_ADMIN_PASSWORD \
    -e INITIAL_ADMIN_DISPLAY_NAME \
    api python -m app.commands.provision_admin
fi

release_compose up -d api backtest-worker data-pipeline-scheduler frontend postgres-backup caddy
wait_for_release_runtime_readiness
mark_current_release "$RELEASE_VERSION"
record_release deployed "$RELEASE_VERSION" "$PREVIOUS_RELEASE_VERSION" "$BACKUP_PATH" deployment_succeeded >/dev/null
DEPLOY_SUCCEEDED=1

release_compose ps
echo "部署就绪：https://$PUBLIC_DOMAIN，发布号：$RELEASE_VERSION"
