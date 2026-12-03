.PHONY: up down test health verify-recovery logs forward

up:
	@bash scripts/deploy.sh

down:
	kubectl delete -f k8s/ --ignore-not-found

test:
	python3 -m unittest discover -s tests -v

health:
	@kubectl wait --for=condition=Ready pod -l app=sre-service -n sre-service --timeout=60s
	@kubectl get pods -n sre-service
	@bash -c ' \
	  kubectl port-forward -n sre-service svc/sre-service 18081:80 >/tmp/sre-health-pf.log 2>&1 & \
	  PID=$$!; trap "kill $$PID >/dev/null 2>&1 || true" EXIT; \
	  sleep 1; \
	  echo "--- GET /healthz ---"; curl -fsS http://127.0.0.1:18081/healthz; echo ""; \
	  echo "--- GET /info ---"; curl -fsS http://127.0.0.1:18081/info; echo ""; \
	'

verify-recovery:
	@bash scripts/verify-recovery.sh

logs:
	kubectl logs -n sre-service -l app=sre-service --tail=50

forward:
	kubectl port-forward -n sre-service svc/sre-service 8080:80
