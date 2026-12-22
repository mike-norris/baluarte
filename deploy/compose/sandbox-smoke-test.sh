#!/usr/bin/env bash
# Starts the sandbox (sandbox.yaml) and checks what a visitor sees (docs/SANDBOX.md):
#
# - the API reports the sandbox environment and the banner every page shows;
# - every persona signs in;
# - the seed left findings, a closed month with costs and an export manifest marked sandbox;
# - adding a connection is refused.
#
# Then removes the stack, including its volume, and the secrets it created.
# Usage: deploy/compose/sandbox-smoke-test.sh   (from any directory)
# BALUARTE_SANDBOX_SMOKE_KEEP=1 keeps the stack running afterwards.
set -euo pipefail

cd "$(dirname "$0")/../.."
project=baluarte-sandbox-smoke
port=${BALUARTE_SANDBOX_PORT:-8089}
export BALUARTE_SANDBOX_PORT=$port
compose=(docker compose -p "$project" -f compose.yaml -f deploy/compose/sandbox.yaml)
base="http://127.0.0.1:$port"
created=()
jar=$(mktemp)

cleanup() {
  rm -f "$jar"
  if [[ ${BALUARTE_SANDBOX_SMOKE_KEEP:-} != 1 ]]; then
    "${compose[@]}" down -v --remove-orphans >/dev/null 2>&1 || true
    for file in ${created[@]+"${created[@]}"}; do rm -f "$file"; done
  fi
}
trap cleanup EXIT

fail() {
  echo "FAIL: $*" >&2
  "${compose[@]}" logs --tail 40 sandbox-seed >&2 || true
  exit 1
}

for file in secrets/postgres_password secrets/app_database_password secrets/backup_database_password secrets/secret_key; do
  if [[ ! -f $file ]]; then
    mkdir -p secrets
    # Readable by the non-root containers on Linux bind mounts; dev-only secrets.
    (umask 022 && openssl rand -base64 32 > "$file")
    created+=("$file")
  fi
done

"${compose[@]}" up -d --build --wait --wait-timeout 600 || fail "the sandbox did not start"

json() { python3 -c "import json,sys; d=json.load(sys.stdin); print($1)"; }

curl -fsS "$base/api/v1/ready" >/dev/null || fail "not ready"
health=$(curl -fsS "$base/api/v1/health")
[[ $(json 'd["environment"]' <<<"$health") == sandbox ]] || fail "health: $health"
echo "ok  ready, environment sandbox"

sandbox=$(curl -fsS "$base/api/v1/auth/sandbox")
banner=$(json 'd["banner"]' <<<"$sandbox")
[[ $banner == Sandbox:* ]] || fail "banner: $banner"
echo "ok  banner: $banner"

# Signing in every persona in a row can pass nginx's sign-in rate limit; curl waits and retries a 429.
retry=(--retry 5 --retry-delay 1)

sign_in() {
  rm -f "$jar"
  curl -fsS "${retry[@]}" -c "$jar" -o /dev/null -X POST "$base/api/v1/auth/sandbox/sign-in" \
    -H 'X-Baluarte-Sandbox: 1' -H 'Content-Type: application/json' -d "{\"persona\":\"$1\"}" ||
    fail "$1 could not sign in"
  csrf=$(curl -fsS "${retry[@]}" -b "$jar" "$base/api/v1/auth/me" | json 'd["csrf_token"]')
}
get() { curl -fsS "${retry[@]}" -b "$jar" "$base/api/v1$1"; }

personas=$(json '" ".join(p["key"] for p in d["personas"])' <<<"$sandbox")
[[ -n $personas ]] || fail "no personas offered"
for persona in $personas; do
  sign_in "$persona"
  me=$(get /auth/me)
  [[ $(json 'd["environment"]' <<<"$me") == sandbox ]] || fail "$persona: $me"
done
echo "ok  every persona signs in: $personas"

sign_in sam
findings=$(get /findings | json 'len(d["items"])')
[[ $findings -gt 0 ]] || fail "no open findings"
echo "ok  $findings open findings"

sign_in fran
closed=$(get /finance/periods | json 'json.dumps(d["closes"][0])')
month=$(json 'd["month"]' <<<"$closed")
actual=$(json 'd["totals"]["actual"]' <<<"$closed")
python3 -c "import sys; sys.exit(0 if float('$actual') > 0 else 1)" || fail "$month costs $actual"
echo "ok  $month closed with $actual in actual costs"

zip=$(mktemp)
curl -fsS -b "$jar" -o "$zip" "$base/api/v1/finance/exports?month=$month" || fail "cost export"
mark=$(python3 - "$zip" <<'EOF'
import json, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    name = next(n for n in z.namelist() if n.endswith("manifest.json"))
    print(json.loads(z.read(name)).get("environment"))
EOF
)
rm -f "$zip"
[[ $mark == sandbox ]] || fail "the export manifest is marked '$mark'"
echo "ok  the cost export's manifest is marked sandbox"

sign_in alex
code=$(curl -sS -b "$jar" -o /dev/null -w '%{http_code}' -X POST "$base/api/v1/connections" \
  -H "X-CSRF-Token: $csrf" -H 'Content-Type: application/json' \
  -d '{"name":"real","url":"https://gitlab.com","token":"not-a-token"}')
[[ $code == 409 ]] || fail "adding a connection answered $code, not 409"
echo "ok  adding a connection is refused"

echo "sandbox smoke test passed"
