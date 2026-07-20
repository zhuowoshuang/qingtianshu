#!/usr/bin/env sh
set -eu
[ "$#" -ge 2 ] && [ "$#" -le 3 ] || { echo "用法: $0 <公网域名> <ACME邮箱> [release-version]" >&2; exit 1; }
command -v openssl >/dev/null 2>&1 || { echo "缺少 openssl" >&2; exit 1; }
ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/../.." && pwd)
TARGET=$ROOT/infra/.env.production
[ ! -e "$TARGET" ] || { echo "$TARGET 已存在，拒绝覆盖" >&2; exit 1; }
umask 077
RELEASE_VERSION=${3:-bootstrap-$(date +%Y%m%d%H%M%S)}
cat >"$TARGET" <<EOF
RELEASE_VERSION=$RELEASE_VERSION
QINGSHU_BACKEND_IMAGE=registry.example.com/qingshu/backend
QINGSHU_FRONTEND_IMAGE=registry.example.com/qingshu/frontend
PUBLIC_DOMAIN=$1
ACME_EMAIL=$2
POSTGRES_DB=qingshu
POSTGRES_USER=qingshu_app
POSTGRES_PASSWORD=$(openssl rand -hex 32)
REDIS_PASSWORD=$(openssl rand -hex 32)
JWT_SECRET_KEY=$(openssl rand -hex 48)
BACKUP_RETENTION_DAYS=7
BACKUP_DIR=./backups
SQLITE_IMPORT_PATH=../backend/stock_agent.db
TUSHARE_TOKEN=
IFIND_AUTH_TOKEN=
IFIND_MCP_BASE_URL=
AI_API_BASE_URL=
AI_API_KEY=
AI_MODEL=
EOF
echo "已生成 $TARGET；请填写真实镜像仓库与已授权的数据源配置，并妥善保管该文件。"
