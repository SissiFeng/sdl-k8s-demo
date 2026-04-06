##############################################################################
# SDL Experiment Queue API — Makefile
##############################################################################

IMAGE_NAME   ?= sdl-queue
IMAGE_TAG    ?= latest
REGISTRY     ?= # e.g. ghcr.io/youruser
FULL_IMAGE   := $(if $(REGISTRY),$(REGISTRY)/$(IMAGE_NAME):$(IMAGE_TAG),$(IMAGE_NAME):$(IMAGE_TAG))
K8S_NS       := sdl-demo
LOCAL_PORT   ?= 8080
NODE_PORT    ?= 30080
KIND_CLUSTER ?= sdl-demo

.PHONY: all build push deploy undeploy load-test port-forward logs clean \
        kind-create kind-load lint typecheck test ci

# ── Meta ─────────────────────────────────────────────────────────────────────

all: build deploy  ## Build image and deploy to local cluster

# ── Docker ───────────────────────────────────────────────────────────────────

build:  ## Build Docker image
	docker build -t $(FULL_IMAGE) .

push: build  ## Push image to registry (set REGISTRY=)
	docker push $(FULL_IMAGE)

# ── Kind cluster helpers ──────────────────────────────────────────────────────

kind-create:  ## Create a local kind cluster
	kind create cluster --name $(KIND_CLUSTER) --wait 60s

kind-load: build  ## Load local image into kind cluster
	kind load docker-image $(FULL_IMAGE) --name $(KIND_CLUSTER)

# ── Kubernetes ────────────────────────────────────────────────────────────────

deploy: kind-load  ## Deploy all manifests to sdl-demo namespace
	kubectl apply -f k8s/namespace.yaml
	kubectl apply -f k8s/configmap.yaml
	kubectl apply -f k8s/deployment.yaml
	kubectl apply -f k8s/service.yaml
	kubectl apply -f k8s/hpa.yaml
	kubectl rollout status deployment/sdl-queue -n $(K8S_NS) --timeout=90s
	@echo ""
	@echo "Service available at NodePort: http://localhost:$(NODE_PORT)"

undeploy:  ## Remove all resources from the cluster
	kubectl delete -f k8s/ --ignore-not-found

# ── Local development ─────────────────────────────────────────────────────────

run:  ## Run the API locally (no Docker)
	uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

port-forward:  ## Forward NodePort → localhost:LOCAL_PORT
	kubectl port-forward svc/sdl-queue $(LOCAL_PORT):80 -n $(K8S_NS)

logs:  ## Tail logs from all sdl-queue pods
	kubectl logs -f -l app=sdl-queue -n $(K8S_NS) --max-log-requests 10

# ── Load testing ──────────────────────────────────────────────────────────────

load-test:  ## Run headless Locust load test against NodePort
	bash locust/run_load_test.sh http://localhost:$(NODE_PORT)

# ── Quality gates ─────────────────────────────────────────────────────────────

lint:  ## Lint with ruff
	ruff check app/ tests/
	ruff format --check app/ tests/

typecheck:  ## Type-check with mypy
	mypy app/ --strict

test:  ## Run unit tests
	pytest tests/ -v --tb=short

ci: lint typecheck test  ## Run all quality gates (lint + types + tests)

# ── Cleanup ───────────────────────────────────────────────────────────────────

clean:  ## Remove build artifacts and reports
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete 2>/dev/null || true
	rm -rf .mypy_cache .ruff_cache .pytest_cache reports/
	docker rmi $(FULL_IMAGE) 2>/dev/null || true

# ── Help ──────────────────────────────────────────────────────────────────────

help:  ## Show this help
	@awk 'BEGIN {FS = ":.*##"; printf "\nUsage:\n  make \033[36m<target>\033[0m\n\nTargets:\n"} \
	     /^[a-zA-Z_-]+:.*?##/ { printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

.DEFAULT_GOAL := help
