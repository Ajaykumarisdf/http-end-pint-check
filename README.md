# sre-hello-service

A minimal, production-minded Python HTTP service packaged as a container and deployed to local Kubernetes with one command.

## Endpoints

- `GET /healthz` — Returns `200 {"status": "ok", "uptime_seconds": ..., "version": ...}` when healthy, or `503` while shutting down.
- `GET /info` (and `GET /`) — Returns service metadata, pod hostname, uptime, and an in-memory request counter.
- `POST /debug/crash` — Exits the process with status `1` **only** when `ALLOW_CRASH_TEST=true` (disabled by default; enabled in `k8s/deployment.yaml` so crash recovery can be verified locally).

## Prerequisites

- `docker`
- `kubectl` configured against a local cluster (`k3s`, `kind`, `minikube`, or Docker Desktop)
- `make` and `python3`

## Quick Start (One Command)

```bash
make up
```

This builds `sre-service:local`, loads it into your local Kubernetes runtime (`kind`, `minikube`, `k3s`, or Docker Desktop), deploys the `sre-service` namespace/deployment/service, and waits for the rollout to become ready.

## How to Tell It Is Healthy

Run:

```bash
make health
```

This verifies the pod is `Ready` (passing Kubernetes `readinessProbe` and `livenessProbe` on `/healthz`) and queries both endpoints via port-forward:

```json
{"status": "ok", "uptime_seconds": 12.345, "version": "0.1.0"}
{"service": "sre-hello-service", "version": "0.1.0", "hostname": "sre-service-...", "uptime_seconds": 12.35, "requests_served": 1, "endpoints": ["/healthz", "/info"]}
```

You can also inspect Kubernetes status directly or keep a local port open:

```bash
kubectl get pods,svc -n sre-service
make forward   # exposes http://localhost:8080
# or on k3s / Docker Desktop via NodePort:
curl -s http://localhost:30880/healthz
```

## Verify Self-Healing (Crash Recovery)

```bash
make verify-recovery
```

This checks `/healthz`, triggers a crash (`POST /debug/crash` -> `os._exit(1)`), waits for kubelet to automatically restart the container and pass `readinessProbe`, and confirms the restart count incremented and `/healthz` returns `200` again.

## Run Tests

```bash
make test
```

Runs the Python `unittest` suite (`tests/test_server.py`) with zero external dependencies.

## Clean Up

```bash
make down
```

## What I'd Change With More Time

- **Use a container registry instead of node-local image import**: Currently `scripts/deploy.sh` imports the locally built image into `kind`/`minikube`/`k3s` (and pins to the local node on multi-node `k3s` so worker nodes don't fail pulling `:local`). Pushing versioned, immutable image digests to a local OCI registry or GHCR would allow Kubernetes to schedule replicas freely across all worker nodes.
- **High availability & zero-downtime rollouts**: Run `replicas >= 2` with `podAntiAffinity`, a `PodDisruptionBudget`, and explicit `rollingUpdate` settings (`maxUnavailable: 0`) alongside `preStop` / graceful `SIGTERM` connection draining.
- **Observability & CI**: Add a `/metrics` endpoint for Prometheus scraping, structured request duration histograms, and a GitHub Actions workflow running `unittest`, `hadolint`, and `kubeconform`.
