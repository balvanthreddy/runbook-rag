.DEFAULT_GOAL := help
PYTHON ?= python3
COMPOSE ?= docker compose

.PHONY: help install lint format typecheck test test-integration eval run ingest db-up db-down compose-up compose-down docker-build helm-lint clean

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

install: ## Install package with dev dependencies
	$(PYTHON) -m pip install -e ".[dev]"

lint: ## Run ruff linter
	ruff check src tests
	ruff format --check src tests

format: ## Auto-format and fix lint issues
	ruff format src tests
	ruff check --fix src tests

typecheck: ## Run mypy
	mypy src

test: ## Run unit tests
	pytest -m "not integration" --cov --cov-report=term-missing

test-integration: ## Run integration tests (needs RAG_TEST_DATABASE_URL)
	pytest -m integration -v

eval: ## Run the evaluation harness against the golden dataset
	runbook-rag-eval --golden-set evals/golden_set.yaml --report evals/reports/latest.json

run: ## Run the API locally with reload
	uvicorn runbook_rag.api.main:create_app --factory --reload --port 8080

ingest: ## Ingest the sample documents
	runbook-rag-ingest sample_docs

db-up: ## Start only the pgvector database
	$(COMPOSE) up -d db

db-down: ## Stop the database
	$(COMPOSE) down

compose-up: ## Start the full local stack (db + api)
	$(COMPOSE) up -d --build

compose-obs: ## Start the stack with Prometheus and Grafana
	$(COMPOSE) --profile obs up -d --build

compose-down: ## Tear down the local stack
	$(COMPOSE) --profile obs down -v

docker-build: ## Build the container image
	docker build -t runbook-rag:local .

helm-lint: ## Lint the Helm chart
	helm lint deploy/helm/runbook-rag

clean: ## Remove build artifacts and caches
	rm -rf build dist *.egg-info .pytest_cache .mypy_cache .ruff_cache .coverage htmlcov
