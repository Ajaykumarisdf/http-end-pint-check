#!/usr/bin/env bash
set -euo pipefail

NAMESPACE="sre-service"
LOCAL_PORT="${LOCAL_PORT:-18080}"

cleanup() {
  if [[ -n "${PF_PID:-}" ]]; then
    kill "${PF_PID}" >/dev/null 2>&1 || true
    wait "${PF_PID}" >/dev/null 2>&1 || true
  fi
}
trap cleanup EXIT

start_port_forward() {
  cleanup
  kubectl port-forward -n "${NAMESPACE}" svc/sre-service "${LOCAL_PORT}:80" >/tmp/sre-pf.log 2>&1 &
  PF_PID=$!
  for _ in $(seq 1 20); do
    if python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:${LOCAL_PORT}/healthz', timeout=1)" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.5
  done
  echo "Port-forward failed to become reachable" >&2
  cat /tmp/sre-pf.log >&2 || true
  return 1
}

echo "==> Checking initial pod state"
POD_NAME="$(kubectl get pods -n "${NAMESPACE}" -l app=sre-service -o jsonpath='{.items[0].metadata.name}')"
BEFORE_RESTARTS="$(kubectl get pod "${POD_NAME}" -n "${NAMESPACE}" -o jsonpath='{.status.containerStatuses[0].restartCount}')"
echo "Pod: ${POD_NAME}, initial restarts: ${BEFORE_RESTARTS}"

start_port_forward
echo "==> Initial /healthz:"
curl -fsS "http://127.0.0.1:${LOCAL_PORT}/healthz"
echo ""

echo "==> Triggering simulated crash via POST /debug/crash"
curl -fsS -X POST "http://127.0.0.1:${LOCAL_PORT}/debug/crash"
echo ""
cleanup

echo "==> Waiting for Kubernetes to restart container and pass readinessProbe..."
for _ in $(seq 1 40); do
  AFTER_RESTARTS="$(kubectl get pod "${POD_NAME}" -n "${NAMESPACE}" -o jsonpath='{.status.containerStatuses[0].restartCount}' 2>/dev/null || echo 0)"
  READY="$(kubectl get pod "${POD_NAME}" -n "${NAMESPACE}" -o jsonpath='{.status.containerStatuses[0].ready}' 2>/dev/null || echo false)"
  if [[ "${AFTER_RESTARTS}" -gt "${BEFORE_RESTARTS}" && "${READY}" == "true" ]]; then
    break
  fi
  sleep 1
done

AFTER_RESTARTS="$(kubectl get pod "${POD_NAME}" -n "${NAMESPACE}" -o jsonpath='{.status.containerStatuses[0].restartCount}')"
READY="$(kubectl get pod "${POD_NAME}" -n "${NAMESPACE}" -o jsonpath='{.status.containerStatuses[0].ready}')"
echo "Pod: ${POD_NAME}, restarts after crash: ${AFTER_RESTARTS}, ready: ${READY}"

if [[ "${AFTER_RESTARTS}" -le "${BEFORE_RESTARTS}" || "${READY}" != "true" ]]; then
  echo "FAIL: Pod did not restart and recover as expected" >&2
  exit 1
fi

start_port_forward
echo "==> Recovered /healthz:"
curl -fsS "http://127.0.0.1:${LOCAL_PORT}/healthz"
echo ""
echo "==> Self-healing verified!"
