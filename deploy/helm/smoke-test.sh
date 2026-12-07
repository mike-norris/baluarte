#!/usr/bin/env bash
# Builds the images, installs the chart into a throwaway kind cluster, runs checks, then deletes the cluster.
# Requires docker, kind, helm and kubectl. Usage: deploy/helm/smoke-test.sh   (from any directory)
set -euo pipefail

cd "$(dirname "$0")/../.."
cluster=baluarte-smoke
release=baluarte
namespace=baluarte
tag=smoke
chart=deploy/helm/baluarte
kubectl=(kubectl --context "kind-$cluster" -n "$namespace")

fail() { echo "FAIL: $*" >&2; exit 1; }
cleanup() { kind delete cluster --name "$cluster" >/dev/null 2>&1 || true; }
trap cleanup EXIT

for values in "$chart"/ci/*-values.yaml; do
  helm lint --strict "$chart" -f "$values" >/dev/null
done
echo "ok  helm lint"

docker build -q -t "baluarte-app:$tag" backend >/dev/null
docker build -q -t "baluarte-web:$tag" frontend >/dev/null
docker build -q -t "baluarte-backup:$tag" deploy/backup >/dev/null
echo "ok  images built"

kind create cluster --name "$cluster" --wait 120s
kind load docker-image --name "$cluster" "baluarte-app:$tag" "baluarte-web:$tag" "baluarte-backup:$tag"

# The backup files' claim belongs to the operator, not the release.
"${kubectl[@]}" create namespace "$namespace" >/dev/null
"${kubectl[@]}" apply -f - >/dev/null <<'YAML'
apiVersion: v1
kind: PersistentVolumeClaim
metadata: {name: baluarte-backups}
spec: {accessModes: [ReadWriteOnce], resources: {requests: {storage: 1Gi}}}
YAML

helm install "$release" "$chart" \
  --kube-context "kind-$cluster" \
  --namespace "$namespace" --create-namespace \
  -f "$chart/ci/dev-database-values.yaml" -f "$chart/ci/backup-values.yaml" \
  --set global.imageRegistry="" \
  --set api.image.tag="$tag" --set web.image.tag="$tag" --set backup.image.tag="$tag" \
  --set api.podDisruptionBudget.enabled=true --set web.podDisruptionBudget.enabled=true \
  --set worker.podDisruptionBudget.enabled=true \
  --wait --timeout 300s
echo "ok  helm install"

"${kubectl[@]}" wait --for=condition=complete --timeout=120s job/"$release-migrate-1" >/dev/null \
  || fail "migration job did not complete"
echo "ok  migration job 1 completed"

helm test "$release" --kube-context "kind-$cluster" --namespace "$namespace" --logs

password=$("${kubectl[@]}" get secret "$release-postgresql" -o jsonpath='{.data.password}')
secret_key=$("${kubectl[@]}" get secret "$release-secret-key" -o jsonpath='{.data.secret-key}')
[[ $(base64 -d <<<"$secret_key" | base64 -d | wc -c) -eq 32 ]] || fail "secret key is not 32 bytes"
echo "ok  secret key generated"

api=$("${kubectl[@]}" get pod -l app.kubernetes.io/component=api -o jsonpath='{.items[0].metadata.name}')
created=""
for _ in $(seq 1 30); do
  created=$("${kubectl[@]}" logs "$api" | grep -c "sign in to the web UI as 'admin'" || true)
  [[ $created -gt 0 ]] && break
  sleep 2
done
[[ $created -gt 0 ]] || fail "the built-in administrator was not created"
echo "ok  the built-in administrator was created"

for component in api web worker; do
  pod=$("${kubectl[@]}" get pod -l "app.kubernetes.io/component=$component" -o jsonpath='{.items[0].metadata.name}')
  uid=$("${kubectl[@]}" exec "$pod" -- id -u)
  [[ "$uid" != "0" ]] || fail "$component runs as root"
  if "${kubectl[@]}" exec "$pod" -- touch /should-fail 2>/dev/null; then
    fail "$component root filesystem is writable"
  fi
  echo "ok  $component runs as uid $uid with a read-only root filesystem"
done

[[ $("${kubectl[@]}" get pdb -o name | wc -l) -eq 3 ]] || fail "expected 3 PodDisruptionBudgets"
echo "ok  PodDisruptionBudgets created"

worker=$("${kubectl[@]}" get pod -l app.kubernetes.io/component=worker -o jsonpath='{.items[0].metadata.name}')
"${kubectl[@]}" exec "$worker" -- baluarte-worker healthcheck || fail "worker heartbeat is stale"
echo "ok  worker healthy (heartbeat)"

# NetworkPolicies (kind's kindnet enforces them): the web pod reaches the API, the worker may not.
web=$("${kubectl[@]}" get pod -l app.kubernetes.io/component=web -o jsonpath='{.items[0].metadata.name}')
"${kubectl[@]}" exec "$web" -- wget -q -T 5 -O /dev/null "http://$release-api:8000/api/v1/health" \
  || fail "web pod cannot reach the API"
if "${kubectl[@]}" exec "$worker" -- python -c \
  "import urllib.request; urllib.request.urlopen('http://$release-api:8000/api/v1/health', timeout=5)" \
  2>/dev/null; then
  fail "worker pod reached the API despite the NetworkPolicy"
fi
echo "ok  NetworkPolicies: web reaches the API, the worker does not"

for component in api worker; do
  logs=$("${kubectl[@]}" logs -l "app.kubernetes.io/component=$component" --tail=50)
  grep -q '"logger": "baluarte' <<<"$logs" || fail "$component logs are not structured JSON: $logs"
done
echo "ok  api and worker log JSON lines"

# One backup now, from the CronJob's template, recorded by the backup role.
"${kubectl[@]}" create job --from="cronjob/$release-backup" backup-smoke >/dev/null
"${kubectl[@]}" wait --for=condition=complete --timeout=180s job/backup-smoke >/dev/null \
  || fail "backup job did not complete: $("${kubectl[@]}" logs job/backup-smoke 2>&1 | tail -5)"
recorded=$("${kubectl[@]}" exec "$release-postgresql-0" -- \
  psql -U baluarte -d baluarte -tAc "SELECT status FROM backup_run ORDER BY id DESC LIMIT 1")
[[ $recorded == succeeded ]] || fail "backup_run recorded: $recorded"
"${kubectl[@]}" delete job backup-smoke --wait >/dev/null
echo "ok  backup CronJob writes and records an encrypted backup"

helm upgrade "$release" "$chart" \
  --kube-context "kind-$cluster" --namespace "$namespace" \
  --reuse-values --set web.replicaCount=2 --wait --timeout 120s >/dev/null
[[ $("${kubectl[@]}" get deploy "$release-web" -o jsonpath='{.status.readyReplicas}') -eq 2 ]] \
  || fail "web did not scale to 2 ready replicas"
"${kubectl[@]}" wait --for=condition=complete --timeout=120s job/"$release-migrate-2" >/dev/null \
  || fail "upgrade migration job did not complete"
password_before=$password
password=$("${kubectl[@]}" get secret "$release-postgresql" -o jsonpath='{.data.password}')
[[ "$password" == "$password_before" ]] || fail "dev database password changed on upgrade"
[[ $("${kubectl[@]}" get secret "$release-secret-key" -o jsonpath='{.data.secret-key}') == "$secret_key" ]] \
  || fail "secret key changed on upgrade"
echo "ok  helm upgrade (re-ran migrations, kept database password and secret key)"

helm uninstall "$release" --kube-context "kind-$cluster" --namespace "$namespace" --wait >/dev/null
# The secret key is kept on purpose (helm.sh/resource-policy: keep); remove it to check the rest.
"${kubectl[@]}" delete secret "$release-secret-key" >/dev/null || fail "secret key was not kept on uninstall"
[[ -z $("${kubectl[@]}" get deploy,sts,svc,cm,sa,secret,job,networkpolicy -l "app.kubernetes.io/instance=$release" -o name) ]] \
  || fail "resources left after uninstall"
echo "ok  helm uninstall"

echo "Smoke test passed."
