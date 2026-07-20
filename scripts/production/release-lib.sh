#!/usr/bin/env sh

# Shared production release helpers. The caller must define ROOT, ENV_FILE and COMPOSE_FILE.

validate_release_version() {
  value=${1:-}
  [ -n "$value" ] || { echo "RELEASE_VERSION 不能为空" >&2; return 1; }
  [ "${#value}" -le 64 ] || { echo "RELEASE_VERSION 最长 64 个字符" >&2; return 1; }
  echo "$value" | grep -Eq '^[A-Za-z0-9][A-Za-z0-9._-]*$' || {
    echo "RELEASE_VERSION 只能包含字母、数字、点、下划线和连字符" >&2
    return 1
  }
  lower=$(printf '%s' "$value" | tr '[:upper:]' '[:lower:]')
  case "$lower" in
    latest|current|stable|production|prod)
      echo "RELEASE_VERSION 不能使用可变标签 $value" >&2
      return 1
      ;;
  esac
}

validate_image_repository() {
  value=${1:-}
  [ -n "$value" ] || { echo "镜像仓库不能为空" >&2; return 1; }
  echo "$value" | grep -Eq '^([A-Za-z0-9.-]+(:[0-9]+)?/)*[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$' || {
    echo "镜像仓库格式无效：$value" >&2
    return 1
  }
}

resolve_backup_dir() {
  configured=${BACKUP_DIR:-./backups}
  case "$configured" in
    /*) printf '%s\n' "$configured" ;;
    *)
      env_dir=$(CDPATH= cd -- "$(dirname "$ENV_FILE")" && pwd)
      printf '%s/%s\n' "$env_dir" "$configured"
      ;;
  esac
}

release_compose() {
  docker compose --env-file "$ENV_FILE" -f "$COMPOSE_FILE" "$@"
}

init_release_state() {
  RELEASE_STATE_DIR=${RELEASE_STATE_DIR:-$ROOT/infra/releases}
  RELEASE_HISTORY_DIR=$RELEASE_STATE_DIR/history
  RELEASE_LOCK_DIR=$RELEASE_STATE_DIR/.release-lock
  mkdir -p "$RELEASE_HISTORY_DIR"
}

acquire_release_lock() {
  init_release_state
  if ! mkdir "$RELEASE_LOCK_DIR" 2>/dev/null; then
    echo "已有发布或回退任务正在执行：$RELEASE_LOCK_DIR" >&2
    return 1
  fi
  printf '%s\n' "$$" > "$RELEASE_LOCK_DIR/pid"
}

release_release_lock() {
  [ -n "${RELEASE_LOCK_DIR:-}" ] || return 0
  rm -f "$RELEASE_LOCK_DIR/pid"
  rmdir "$RELEASE_LOCK_DIR" 2>/dev/null || true
}

read_current_release() {
  init_release_state
  current_file=$RELEASE_STATE_DIR/current-release
  [ -f "$current_file" ] || return 1
  current=$(sed -n '1p' "$current_file")
  validate_release_version "$current" >/dev/null
  printf '%s\n' "$current"
}

mark_current_release() {
  release=$1
  validate_release_version "$release"
  init_release_state
  current_file=$RELEASE_STATE_DIR/current-release
  tmp=$current_file.tmp.$$
  umask 077
  printf '%s\n' "$release" > "$tmp"
  mv "$tmp" "$current_file"
}

record_release() {
  status=$1
  release=$2
  previous=${3:-}
  backup=${4:-}
  detail=${5:-none}

  validate_release_version "$release"
  if [ -n "$previous" ]; then validate_release_version "$previous"; fi
  case "$status" in deploying|deployed|failed|rolling_back|rolled_back) :;; *) echo "无效发布状态：$status" >&2; return 1;; esac
  echo "$detail" | grep -Eq '^[A-Za-z0-9._-]+$' || { echo "无效发布详情" >&2; return 1; }

  init_release_state
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  recorded_at=$(date -u +%Y-%m-%dT%H:%M:%SZ)
  backup_name=none
  if [ -n "$backup" ]; then backup_name=$(basename "$backup"); fi
  echo "$backup_name" | grep -Eq '^[A-Za-z0-9._-]+$' || { echo "无效备份文件名" >&2; return 1; }
  compose_sha256=$(sha256sum "$COMPOSE_FILE" | awk '{print $1}')
  git_commit=unknown
  if command -v git >/dev/null 2>&1; then
    candidate=$(git -C "$ROOT" rev-parse --verify HEAD 2>/dev/null || true)
    case "$candidate" in *[!0-9a-fA-F]*|'') :;; *) git_commit=$candidate;; esac
  fi

  record=$RELEASE_HISTORY_DIR/${stamp}_${release}_${status}_$$.json
  tmp=$record.tmp
  umask 077
  printf '{\n  "release_version": "%s",\n  "previous_release_version": "%s",\n  "status": "%s",\n  "recorded_at": "%s",\n  "backup_file": "%s",\n  "compose_sha256": "%s",\n  "git_commit": "%s",\n  "detail": "%s"\n}\n' \
    "$release" "$previous" "$status" "$recorded_at" "$backup_name" "$compose_sha256" "$git_commit" "$detail" > "$tmp"
  mv "$tmp" "$record"
  printf '%s\n' "$record"
}

wait_for_application_readiness() {
  attempts=${RELEASE_READY_ATTEMPTS:-30}
  interval=${RELEASE_READY_INTERVAL_SECONDS:-2}
  echo "$attempts" | grep -Eq '^[1-9][0-9]*$' || { echo "RELEASE_READY_ATTEMPTS 必须为正整数" >&2; return 1; }
  echo "$interval" | grep -Eq '^[1-9][0-9]*$' || { echo "RELEASE_READY_INTERVAL_SECONDS 必须为正整数" >&2; return 1; }

  attempt=1
  while [ "$attempt" -le "$attempts" ]; do
    if release_compose exec -T api python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/ready', timeout=5).read()" >/dev/null 2>&1 \
      && release_compose exec -T frontend node -e "fetch('http://127.0.0.1:3000/login').then(r=>{if(!r.ok)process.exit(1)}).catch(()=>process.exit(1))" >/dev/null 2>&1; then
      return 0
    fi
    attempt=$((attempt + 1))
    sleep "$interval"
  done

  echo "应用就绪检查超时" >&2
  release_compose ps >&2 || true
  echo "Automatic log output is disabled to avoid exposing secrets. Inspect logs only from a restricted operator session." >&2
  return 1
}

verify_release_runtime_services() {
  running_services=$(release_compose ps --status running --services 2>/dev/null || true)
  missing_services=
  for service in api backtest-worker data-pipeline-scheduler frontend; do
    if ! printf '%s\n' "$running_services" | grep -Fx "$service" >/dev/null 2>&1; then
      missing_services="${missing_services}${missing_services:+ }$service"
    fi
  done

  if [ -n "$missing_services" ]; then
    echo "Required runtime services are not running: $missing_services" >&2
    release_compose ps >&2 || true
    echo "Automatic log output is disabled to avoid exposing secrets. Inspect logs only from a restricted operator session." >&2
    return 1
  fi
}

wait_for_release_runtime_readiness() {
  wait_for_application_readiness
  verify_release_runtime_services
}
