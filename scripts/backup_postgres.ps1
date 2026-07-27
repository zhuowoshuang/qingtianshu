[CmdletBinding()]
param(
    [string]$HostName = "119.91.57.57",
    [string]$SshUser = "ubuntu",
    [string]$RemoteRoot = "/opt/qingshu"
)

$ErrorActionPreference = "Stop"
$target = "$SshUser@$HostName"
$remote = @'
set -euo pipefail
cd /opt/qingshu/current
set -a
. /opt/qingshu/.env
set +a
timestamp="$(date -u +%Y%m%dT%H%M%SZ)"
output="/opt/qingshu/backups/qingshu-${timestamp}.dump"
umask 077
docker compose exec -T postgres pg_dump \
  -Fc --no-owner --no-acl \
  -U "${POSTGRES_USER}" "${POSTGRES_DB}" > "${output}"
test -s "${output}"
sha256sum "${output}" > "${output}.sha256"
printf '%s\n' "${output}"
'@
$remote = $remote.Replace("/opt/qingshu", $RemoteRoot)
& ssh $target $remote
if ($LASTEXITCODE -ne 0) {
    throw "PostgreSQL backup failed"
}
