# SpeakMate AI — developer commands. Run `make help` for a summary.
SHELL := /bin/bash
.DEFAULT_GOAL := help

API_DIR := apps/api
WEB_DIR := apps/web
UV := env -u VIRTUAL_ENV uv

.PHONY: help setup doctor models models-list dev api web test test-api test-web lint typecheck e2e smoke contracts contracts-check migrate audit clean

help: ## Show available commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

setup: ## Install dependencies and create .env (never downloads AI models)
	@./scripts/setup-macos.sh

doctor: ## Check tools, models, Ollama and ports
	@./scripts/doctor.sh

models: ## Download the recommended speech models (~200 MB, asks first)
	@python3 scripts/models.py download --recommended

models-list: ## List downloadable speech models, sizes and licences
	@python3 scripts/models.py list

dev: ## Run the API and the web app together (Ctrl+C stops both)
	@./scripts/dev.sh

api: ## Run only the API (auto-reloads)
	@./scripts/dev.sh api

web: ## Run only the web app
	@./scripts/dev.sh web

test: test-api test-web ## Run all automated tests (no models or network needed)

test-api: ## Backend tests (fake providers; no models needed)
	@cd $(API_DIR) && $(UV) run pytest -q

test-web: ## Frontend unit tests
	@cd $(WEB_DIR) && pnpm test

lint: ## Lint backend and frontend
	@cd $(API_DIR) && $(UV) run ruff check app tests scripts migrations && $(UV) run ruff format --check app tests scripts migrations
	@cd $(WEB_DIR) && pnpm lint

typecheck: ## Static type checks (mypy strict, tsc strict)
	@cd $(API_DIR) && $(UV) run mypy app
	@cd $(WEB_DIR) && pnpm typecheck

e2e: ## Browser acceptance test on the real stack (servers must be running)
	@cd $(WEB_DIR) && pnpm test:e2e e2e/voice-loop.spec.ts

smoke: ## Real-stack protocol smoke test + latency benchmark (API must be running)
	@cd $(API_DIR) && $(UV) run python scripts/live_smoke.py

contracts: ## Regenerate TypeScript API types from the backend
	@pnpm contracts:generate

contracts-check: ## Fail if generated contracts are out of date
	@pnpm contracts:check

migrate: ## Apply database migrations
	@cd $(API_DIR) && $(UV) run alembic upgrade head

audit: ## Check dependencies for known vulnerabilities
	@cd $(API_DIR) && $(UV) run --with pip-audit pip-audit --progress-spinner off || true
	@pnpm audit --prod || true

clean: ## Remove build artefacts and caches (keeps your data and models)
	@rm -rf $(WEB_DIR)/.next $(WEB_DIR)/test-results $(WEB_DIR)/playwright-report
	@find $(API_DIR) -type d \( -name __pycache__ -o -name .pytest_cache -o -name .ruff_cache -o -name .mypy_cache \) -prune -exec rm -rf {} +
