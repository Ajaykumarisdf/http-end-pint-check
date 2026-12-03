#!/usr/bin/env bash
set -euo pipefail

IMAGE="${IMAGE:-sre-service:local}"
NAMESPACE="sre-service"

echo "==> Building container image ${IMAGE}"
docker build -t "${IMAGE}" .

CONTEXT="$(kubectl config current-context 2>/dev/null || true)"
PIN_NODE=""

if [[ "${CONTEXT}" == kind-* ]] && command -v kind >/dev/null 2>&1; then
  CLUSTER_NAME="${CONTEXT#kind-}"
  echo "==> Loading ${IMAGE} into kind cluster (${CLUSTER_NAME})"
  kind load docker-image "${IMAGE}" --name "${CLUSTER_NAME}"
elif [[ "${CONTEXT}" == "minikube" ]] && command -v minikube >/dev/null 2>&1; then
  echo "==> Loading ${IMAGE} into minikube"
  minikube image load "${IMAGE}"
elif command -v k3s >/dev/null 2>&1 && [[ -S /run/k3s/containerd/containerd.sock || -n "$(pgrep -x k3s-server || true)" ]]; then
  echo "==> Importing ${IMAGE} into local k3s containerd"
  if k3s ctr version >/dev/null 2>&1; then
    docker save "${IMAGE}" | k3s ctr images import -
  else
    docker save "${IMAGE}" | sudo k3s ctr images import -
  fi

  NODE_COUNT="$(kubectl get nodes --no-headers 2>/dev/null | wc -l | tr -d ' ')"
  if [[ "${NODE_COUNT}" -gt 1 ]]; then
    LOCAL_HOST="$(hostname)"
    if kubectl get node "${LOCAL_HOST}" >/dev/null 2>&1; then
      PIN_NODE="${LOCAL_HOST}"
      echo "==> Multi-node k3s detected; pinning Deployment to local node (${PIN_NODE}) where image was imported"
    fi
  fi
else
  echo "==> Using local Docker daemon image (${IMAGE}) for Kubernetes"
fi

echo "==> Applying Kubernetes manifests"
kubectl apply -f k8s/namespace.yaml
kubectl apply -f k8s/service.yaml

if [[ -n "${PIN_NODE}" ]]; then
  kubectl patch --local -f k8s/deployment.yaml -p \
    "{\"spec\":{\"template\":{\"spec\":{\"nodeSelector\":{\"kubernetes.io/hostname\":\"${PIN_NODE}\"}}}}}" \
    -o yaml | kubectl apply -f -
else
  kubectl apply -f k8s/deployment.yaml
fi

echo "==> Waiting for rollout to complete"
kubectl rollout status deployment/sre-service -n "${NAMESPACE}" --timeout=120s
kubectl get pods,svc -n "${NAMESPACE}"
