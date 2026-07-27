[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ReleaseSha,
    [string]$HostName = "119.91.57.57",
    [string]$SshUser = "ubuntu",
    [string]$EnvFile = ".env",
    [string]$SourceDatabase = "data/qingshu.db",
    [string]$RemoteRoot = "/opt/qingshu"
)

$ErrorActionPreference = "Stop"
$repoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
$head = (& git -C $repoRoot rev-parse HEAD).Trim()
if ($LASTEXITCODE -ne 0 -or $head -ne $ReleaseSha) {
    throw "ReleaseSha must equal the current committed HEAD"
}
if (-not (Test-Path (Join-Path $repoRoot $EnvFile) -PathType Leaf)) {
    throw "Environment source file not found: $EnvFile"
}

$allowed = @(
    "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB",
    "DATABASE_POOL_MIN_SIZE", "DATABASE_POOL_MAX_SIZE",
    "DATABASE_CONNECT_TIMEOUT_SECONDS", "REDIS_MAXMEMORY", "APP_IMAGE",
    "HERMES_ENABLED", "HERMES_BIN", "HERMES_TIMEOUT_SECONDS",
    "SEC_USER_AGENT", "SESSION_TTL_DAYS",
    "RESEARCH_WORKER_CONCURRENCY", "RESEARCH_MAX_CONCURRENT_PER_USER",
    "RESEARCH_TASK_TIMEOUT_SECONDS", "RESEARCH_TASK_BUDGET_USD",
    "MAX_IMAGE_UPLOAD_BYTES", "MAX_IMAGE_PIXELS",
    "HERMES_ECONOMY_PROVIDER", "HERMES_ECONOMY_MODEL",
    "HERMES_DEEP_PROVIDER", "HERMES_DEEP_MODEL",
    "HERMES_VISION_PROVIDER", "HERMES_VISION_MODEL",
    "MARKET_CACHE_SECONDS", "SECTOR_CACHE_SECONDS",
    "INTRADAY_CACHE_SECONDS", "ARTICLE_MIN_INTERVAL_HOURS",
    "ARTICLE_MAX_PER_24H", "BACKGROUND_MARKET_REFRESH_SECONDS",
    "BACKGROUND_ARTICLE_CHECK_SECONDS", "BACKGROUND_INFO_REFRESH_SECONDS",
    "BACKGROUND_FUNDAMENTALS_REFRESH_SECONDS",
    "BACKGROUND_RESEARCH_REFRESH_SECONDS",
    "BACKGROUND_CALIBRATION_REFRESH_SECONDS",
    "BACKGROUND_DATA_QUALITY_SECONDS",
    "BACKGROUND_MARKET_NEWS_REFRESH_SECONDS",
    "BACKGROUND_MARKET_REVIEW_REFRESH_SECONDS",
    "BACKGROUND_USE_HERMES", "DEFAULT_A_SHARE_SYMBOLS",
    "DEFAULT_RESEARCH_SYMBOLS", "PUBLISH_WITH_HERMES",
    "PUBLISH_MODEL_TIER", "LLM_GATEWAY_ENABLED",
    "LLM_GATEWAY_API_KEY", "LLM_GATEWAY_BASE_URL",
    "LLM_GATEWAY_MODEL", "LLM_GATEWAY_TIMEOUT_SECONDS",
    "LLM_GATEWAY_MAX_TOKENS", "LLM_GATEWAY_THINKING_ENABLED",
    "AI_RESEARCH_SKILL_ENABLED", "AI_RESEARCH_SKILL_PATH",
    "TAVILY_ENABLED", "TAVILY_API_KEY", "TAVILY_BASE_URL",
    "TAVILY_TIMEOUT_SECONDS", "TAVILY_SEARCH_DEPTH",
    "TAVILY_MAX_RESULTS", "TAVILY_SKILL_PATH",
    "STOCK_INTELLIGENCE_CACHE_SECONDS", "TUSHARE_ENABLED",
    "TUSHARE_TOKEN", "TUSHARE_API_URL", "TUSHARE_TIMEOUT_SECONDS"
)
$values = @{}
Get-Content (Join-Path $repoRoot $EnvFile) -Encoding UTF8 | ForEach-Object {
    if ($_ -match '^\s*([A-Za-z_][A-Za-z0-9_]*)=(.*)$') {
        $name = $Matches[1]
        if ($allowed -contains $name) {
            $values[$name] = $Matches[2]
        }
    }
}
if (-not $values.ContainsKey("TUSHARE_TOKEN") -or [string]::IsNullOrWhiteSpace($values["TUSHARE_TOKEN"])) {
    throw "Required deployment variable is missing: TUSHARE_TOKEN"
}
if (-not $values.ContainsKey("POSTGRES_PASSWORD") -or [string]::IsNullOrWhiteSpace($values["POSTGRES_PASSWORD"])) {
    $passwordBytes = [byte[]]::new(24)
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($passwordBytes)
    $values["POSTGRES_PASSWORD"] = [Convert]::ToHexString($passwordBytes).ToLowerInvariant()
}
$values["PRODUCTION_MODE"] = "true"
$values["SESSION_COOKIE_SECURE"] = "true"
$values["QINGSHU_DATA_DIR"] = "/data"
$values["REDIS_URL"] = "redis://redis:6379/0"
$values["BACKGROUND_JOBS_ENABLED"] = "true"
$values["LOCAL_DATA_REFRESH_ENABLED"] = "false"
$values["POSTGRES_USER"] = if ($values["POSTGRES_USER"]) { $values["POSTGRES_USER"] } else { "qingshu" }
$values["POSTGRES_DB"] = if ($values["POSTGRES_DB"]) { $values["POSTGRES_DB"] } else { "qingshu" }
$values["DATABASE_URL"] = "postgresql://$($values["POSTGRES_USER"]):$($values["POSTGRES_PASSWORD"])@postgres:5432/$($values["POSTGRES_DB"])"
$values["APP_IMAGE"] = "qingshu-app:$($ReleaseSha.Substring(0, 12))"

$temporary = Join-Path ([System.IO.Path]::GetTempPath()) ("qingshu-" + [guid]::NewGuid())
[System.IO.Directory]::CreateDirectory($temporary) | Out-Null
try {
    $archive = Join-Path $temporary "release.tar.gz"
    $remoteEnv = Join-Path $temporary "qingshu.env"
    & git -C $repoRoot archive --format=tar.gz --output=$archive $ReleaseSha
    if ($LASTEXITCODE -ne 0) { throw "git archive failed" }
    $envLines = $values.GetEnumerator() |
        Sort-Object Name |
        ForEach-Object { "$($_.Name)=$($_.Value)" }
    [System.IO.File]::WriteAllLines($remoteEnv, $envLines, [System.Text.UTF8Encoding]::new($false))

    $target = "$SshUser@$HostName"
    $releaseDir = "$RemoteRoot/releases/$ReleaseSha"
    $probe = "set -e; test -f /etc/os-release; . /etc/os-release; test `"`$ID`" = ubuntu; df -Pk /; free -m; command -v docker; docker compose version"
    & ssh $target $probe
    if ($LASTEXITCODE -ne 0) { throw "Server prerequisite check failed" }

    $prepare = "sudo install -d -m 755 $RemoteRoot $RemoteRoot/releases $RemoteRoot/backups $releaseDir; sudo chown -R ${SshUser}:${SshUser} $RemoteRoot"
    & ssh $target $prepare
    if ($LASTEXITCODE -ne 0) { throw "Server directory preparation failed" }
    & scp $archive "${target}:$releaseDir/release.tar.gz"
    if ($LASTEXITCODE -ne 0) { throw "Release upload failed" }
    & scp $remoteEnv "${target}:$RemoteRoot/.env.new"
    if ($LASTEXITCODE -ne 0) { throw "Environment upload failed" }
    if (Test-Path (Join-Path $repoRoot $SourceDatabase) -PathType Leaf) {
        & scp (Join-Path $repoRoot $SourceDatabase) "${target}:$releaseDir/qingshu.db"
        if ($LASTEXITCODE -ne 0) { throw "SQLite source upload failed" }
    }

    $activate = @'
set -euo pipefail
root='__ROOT__'
release='__RELEASE__'
cd "${release}"
tar -xzf release.tar.gz
rm release.tar.gz
install -m 600 "${root}/.env.new" "${root}/.env"
rm "${root}/.env.new"
install -m 600 "${root}/.env" "${release}/.env"
chmod 600 /opt/qingshu/.env
previous_release="$(readlink -f "${root}/current" 2>/dev/null || true)"
rollback() {
  status="$?"
  if [ "${status}" -ne 0 ] && [ -n "${previous_release}" ] && [ -f "${previous_release}/docker-compose.yml" ]; then
    cd "${previous_release}"
    docker compose up -d web worker nginx cloudflared || true
  fi
  exit "${status}"
}
trap rollback EXIT
set -a
. "${release}/.env"
set +a
docker build --pull -t "${APP_IMAGE}" .
docker compose up -d postgres redis
docker compose run --rm migrate
if [ -s "${release}/qingshu.db" ]; then
  sha256sum "${release}/qingshu.db" > "${root}/backups/qingshu-sqlite-__SHA__.sha256"
  cp -n "${release}/qingshu.db" "${root}/backups/qingshu-sqlite-__SHA__.db"
  docker compose run --rm \
    -v "${release}/qingshu.db:/import/qingshu.db:ro" \
    web python scripts/import_sqlite_to_postgres.py \
    --source /import/qingshu.db --database-url "${DATABASE_URL}" \
    > "${root}/backups/import-__SHA__.json"
fi
docker compose up -d web worker nginx cloudflared
for attempt in $(seq 1 30); do
  if docker compose exec -T web python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/ready', timeout=5)" >/dev/null 2>&1; then
    break
  fi
  if [ "${attempt}" = 30 ]; then
    docker compose ps
    exit 1
  fi
  sleep 4
done
ln -sfn "${release}" "${root}/current"
docker compose ps
docker compose logs --no-color cloudflared | grep -Eo 'https://[-a-z0-9]+\.trycloudflare\.com' | tail -1
trap - EXIT
'@
    $activate = $activate.Replace("__ROOT__", $RemoteRoot)
    $activate = $activate.Replace("__RELEASE__", $releaseDir)
    $activate = $activate.Replace("__SHA__", $ReleaseSha.Substring(0, 12))
    & ssh $target $activate
    if ($LASTEXITCODE -ne 0) { throw "Release activation failed; current was not switched" }
}
finally {
    if (Test-Path -LiteralPath $temporary) {
        Remove-Item -LiteralPath $temporary -Recurse -Force
    }
}
