#!/usr/bin/env bash
# Builds and starts the Compose stack, checks it, then removes it (including volumes).
# Usage: deploy/compose/smoke-test.sh   (from any directory)
set -euo pipefail

cd "$(dirname "$0")/../.."
project=baluarte-smoke
compose=(docker compose -p "$project")
created=()

backup_dir=$(mktemp -d)
cleanup() {
  "${compose[@]}" --profile backup down -v --remove-orphans >/dev/null 2>&1 || true
  for file in "${created[@]}"; do rm -f "$file"; done
  rm -rf "$backup_dir"
}
trap cleanup EXIT

for file in secrets/postgres_password secrets/app_database_password secrets/backup_database_password secrets/secret_key; do
  if [[ ! -f $file ]]; then
    mkdir -p secrets
    # Readable by the non-root API container on Linux bind mounts; dev-only secrets.
    (umask 022 && openssl rand -base64 32 > "$file")
    created+=("$file")
  fi
done

fail() { echo "FAIL: $*" >&2; exit 1; }

"${compose[@]}" up -d --build --wait --wait-timeout 120

body=$(curl -fsS http://127.0.0.1:8000/api/v1/health) || fail "API health unreachable"
grep -q '"status":"ok"' <<<"$body" || fail "API health body: $body"
echo "ok  api /api/v1/health"

body=$(curl -fsS http://127.0.0.1:8000/api/v1/ready) || fail "API not ready: $(curl -sS http://127.0.0.1:8000/api/v1/ready)"
grep -q '"status":"ready"' <<<"$body" || fail "ready body: $body"
echo "ok  api /api/v1/ready (database migrated)"

[[ $(docker inspect -f '{{.State.ExitCode}}' "$("${compose[@]}" ps -aq migrate)") == 0 ]] || fail "migrate did not exit 0"
echo "ok  migrate exited 0"

body=$(curl -fsS http://127.0.0.1:8080/api/v1/health) || fail "API via web proxy unreachable"
grep -q '"status":"ok"' <<<"$body" || fail "proxied health body: $body"
echo "ok  web proxy /api/v1/health"

# Deny by default: without a session, protected endpoints must not answer 200.
status=$(curl -sS -o /dev/null -w '%{http_code}' http://127.0.0.1:8080/api/v1/auth/me)
[[ $status == 401 ]] || fail "/api/v1/auth/me without a session returned $status, expected 401"
echo "ok  web proxy /api/v1/auth/me refused without a session (401)"
status=$(curl -sS -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:8080/api/v1/gitlab/diagnostics)
[[ $status == 401 ]] || fail "POST /api/v1/gitlab/diagnostics without a session returned $status, expected 401"
echo "ok  web proxy /api/v1/gitlab/diagnostics refused without a session (401)"

# First run: the built-in administrator exists, and its default password only leads to choosing
# a new one (docs/SIGN_IN.md).
for _ in $(seq 1 20); do
  body=$(curl -fsS http://127.0.0.1:8080/api/v1/auth/methods) || fail "sign-in methods unreachable"
  grep -q '"local":true' <<<"$body" && break
  sleep 1
done
grep -q '"local":true' <<<"$body" || fail "no local sign-in offered: $body"
echo "ok  web proxy /api/v1/auth/methods offers local sign-in"
sign_in() {
  curl -sS -o /tmp/baluarte-sign-in.json -w '%{http_code}' -H 'Content-Type: application/json' \
    -H 'X-Baluarte-Sign-In: 1' -d "{\"username\":\"admin\",\"password\":\"$1\"}" \
    http://127.0.0.1:8080/api/v1/auth/local/login
}
status=$(sign_in not-the-password)
[[ $status == 401 ]] || fail "a wrong password returned $status, expected 401"
status=$(sign_in adminO123)
[[ $status == 200 ]] || fail "the default password returned $status, expected 200"
grep -q '"next":"/change-password"' /tmp/baluarte-sign-in.json \
  || fail "the default password did not lead to choosing a new one: $(cat /tmp/baluarte-sign-in.json)"
echo "ok  the built-in administrator signs in once, to choose a new password"

BALUARTE_GITLAB_URL=https://gitlab.example.test docker compose -f compose.yaml -f deploy/compose/gitlab.yaml config -q \
  || fail "GitLab Compose override does not render"
echo "ok  GitLab Compose override renders"

# Structured logs, with OAuth parameters in access-log query strings redacted.
curl -sS -o /dev/null 'http://127.0.0.1:8080/api/v1/auth/callback?code=SMOKECODE123&state=SMOKESTATE456'
api_logs=$("${compose[@]}" logs --no-log-prefix api)
grep -q '"logger": "uvicorn.access"' <<<"$api_logs" || fail "api access log is not JSON"
grep -q 'auth/callback' <<<"$api_logs" || fail "callback request was not logged"
! grep -qE 'SMOKECODE123|SMOKESTATE456' <<<"$api_logs" || fail "OAuth parameters leaked into api logs"
echo "ok  api logs are JSON and redact OAuth parameters"

grep -q '<div id="root">' <<<"$(curl -fsS http://127.0.0.1:8080/)" || fail "web index not served"
echo "ok  web /"

grep -q '<div id="root">' <<<"$(curl -fsS http://127.0.0.1:8080/inventory)" || fail "SPA deep link not served"
echo "ok  web /inventory (SPA fallback)"

grep -q '<div id="root">' <<<"$(curl -fsS 'http://127.0.0.1:8080/sign-in?error=expired')" || fail "sign-in page not served"
echo "ok  web /sign-in (sign-in error landing page)"

headers=$(curl -fsSI http://127.0.0.1:8080/ | tr -d '\r')
grep -qi '^content-security-policy:' <<<"$headers" || fail "missing Content-Security-Policy"
grep -qi '^server: nginx$' <<<"$headers" || fail "nginx version exposed in Server header"
echo "ok  web security headers"

for service in api web worker; do
  uid=$("${compose[@]}" exec -T "$service" id -u)
  [[ "$uid" != "0" ]] || fail "$service runs as root"
  echo "ok  $service runs as uid $uid"
done

[[ $(docker inspect -f '{{.State.Health.Status}}' "$("${compose[@]}" ps -q worker)") == healthy ]] \
  || fail "worker is not healthy"
echo "ok  worker healthy (heartbeat)"

worker_id=$("${compose[@]}" ps -q worker)
"${compose[@]}" stop -t 30 worker >/dev/null
[[ $(docker inspect -f '{{.State.ExitCode}}' "$worker_id") == 0 ]] || fail "worker did not exit cleanly on SIGTERM"
# A here-string, not a pipe: grep -q stops reading early, and pipefail would fail on SIGPIPE.
grep -q "received SIGTERM" <<<"$(docker logs "$worker_id" 2>&1)" || fail "worker did not handle SIGTERM"
echo "ok  worker stops cleanly on SIGTERM"

"${compose[@]}" exec -T db pg_isready -U baluarte -d baluarte >/dev/null || fail "database not ready"
echo "ok  db ready"

# Scheduled backups: one encrypted run, recorded in backup_run, restorable with the private key.
"${compose[@]}" --profile backup build -q backup
chmod 777 "$backup_dir"
identity=$(docker run --rm --entrypoint age-keygen baluarte-backup:dev 2>/dev/null)
recipient=$(grep -oE 'age1[0-9a-z]+' <<<"$identity" | head -1)
BALUARTE_BACKUP_RECIPIENT=$recipient BALUARTE_BACKUP_DIR=$backup_dir \
  "${compose[@]}" --profile backup run --rm backup once >/dev/null || fail "backup run failed"
# Backups are written 0600 for uid 70, so inspect them from inside the image.
in_backup() { docker run --rm -v "$backup_dir:/backups:ro" --entrypoint sh baluarte-backup:dev -c "$@"; }
file=$(in_backup 'cd /backups && ls baluarte-*.dump.age')
[[ -n $file ]] || fail "no backup file written"
recorded=$("${compose[@]}" exec -T db psql -U baluarte -d baluarte -tAc \
  "SELECT status || ' ' || file_name || ' ' || sha256 FROM backup_run ORDER BY id DESC LIMIT 1")
[[ $recorded == "succeeded $file $(in_backup "sha256sum /backups/$file" | cut -d' ' -f1)" ]] \
  || fail "backup_run does not match the file: $recorded"
[[ $(in_backup "head -c 21 /backups/$file") == "age-encryption.org/v1" ]] || fail "backup file is not age-encrypted"
in_backup "! grep -qa audit_event /backups/$file" || fail "backup file contains plaintext"
# Captured first: grep -q would stop reading early, and pipefail would then fail on SIGPIPE.
listing=$(docker run --rm -i -v "$backup_dir:/backups:ro" -e IDENTITY="$(grep '^AGE-SECRET-KEY-' <<<"$identity")" \
  --entrypoint sh baluarte-backup:dev -c \
  "printf '%s\\n' \"\$IDENTITY\" > /tmp/key && age -d -i /tmp/key /backups/$file | pg_restore --list") \
  || fail "backup does not decrypt"
grep -q 'TABLE DATA public audit_event' <<<"$listing" || fail "backup does not decrypt to a restorable dump"
echo "ok  backup profile writes an encrypted, recorded, restorable backup"

echo "Smoke test passed."
