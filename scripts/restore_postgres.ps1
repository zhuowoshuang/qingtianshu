[CmdletBinding()]
param(
    [string]$HostName = "119.91.57.57",
    [string]$SshUser = "ubuntu",
    [string]$RemoteRoot = "/opt/qingshu",
    [string]$BackupPath = "",
    [switch]$VerifyOnly
)

$ErrorActionPreference = "Stop"
$target = "$SshUser@$HostName"
$backupArg = if ($BackupPath) { $BackupPath } else { "__LATEST__" }
$remote = @'
set -euo pipefail
cd /opt/qingshu/current
set -a
. /opt/qingshu/.env
set +a
backup_path='__BACKUP__'
if [ "${backup_path}" = "__LATEST__" ]; then
  backup_path="$(find /opt/qingshu/backups -maxdepth 1 -type f -name 'qingshu-*.dump' -printf '%T@ %p\n' | sort -nr | head -1 | cut -d' ' -f2-)"
fi
test -n "${backup_path}"
test -s "${backup_path}"
restore_db="qingshu_restore_check_$(date -u +%Y%m%d%H%M%S)"
cleanup() {
  docker compose exec -T postgres psql -v ON_ERROR_STOP=1 \
    -U "${POSTGRES_USER}" -d postgres \
    -c "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname='${restore_db}' AND pid <> pg_backend_pid();" >/dev/null
  docker compose exec -T postgres psql -v ON_ERROR_STOP=1 \
    -U "${POSTGRES_USER}" -d postgres \
    -c "DROP DATABASE IF EXISTS ${restore_db};" >/dev/null
}
trap cleanup EXIT
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 \
  -U "${POSTGRES_USER}" -d postgres \
  -c "CREATE DATABASE ${restore_db};" >/dev/null
cat "${backup_path}" | docker compose exec -T postgres pg_restore \
  --exit-on-error --no-owner --no-acl \
  -U "${POSTGRES_USER}" -d "${restore_db}"
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 \
  -U "${POSTGRES_USER}" -d "${restore_db}" -Atc \
  "SELECT migration_id FROM schema_migrations ORDER BY migration_id DESC LIMIT 1;"
docker compose exec -T postgres psql -v ON_ERROR_STOP=1 \
  -U "${POSTGRES_USER}" -d "${restore_db}" -Atc \
  "SELECT 'users=' || COUNT(*) FROM users UNION ALL SELECT 'research_tasks=' || COUNT(*) FROM ai_research_runs;"
printf 'restore verification passed: %s\n' "${backup_path}"
'@
$remote = $remote.Replace("/opt/qingshu", $RemoteRoot)
$remote = $remote.Replace("__BACKUP__", $backupArg.Replace("'", "'\''"))
& ssh $target $remote
if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL restore verification failed"
}
