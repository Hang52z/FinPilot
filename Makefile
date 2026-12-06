# Docker-first entry points. Run `make` to list targets.
.DEFAULT_GOAL := help
TEST := docker compose -f docker-compose.test.yml

help: ## List targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

up: ## Start database, backend (http://localhost:8000) and the background worker
	docker compose up --build

down: ## Stop the development stack
	docker compose down

check: check-backend check-mobile ## Run every check CI runs

check-backend: ## Lint, types, migrations and tests for the backend
	$(TEST) build backend
	$(TEST) run --rm backend; status=$$?; $(TEST) down -v; exit $$status

check-mobile: ## Lint, types, tests and web build for the app
	$(TEST) --profile mobile run --rm mobile

user: ## Add an account, or set a new password for one (works while sign-up is closed)
	docker compose run --rm backend python -m app.auth.cli user

secret: ## Print an AUTH_SECRET line for .env
	docker compose run --rm --no-deps backend python -m app.auth.cli secret

backup: ## Back up the database to backups/ (keep the files private)
	sh scripts/backup.sh

restore-check: ## Restore the newest backup into a scratch database and compare it with the live one
	sh scripts/restore-check.sh

eval: ## Ask the research assistant the evaluation questions (needs LLM_* and data providers)
	docker compose run --rm backend python -m app.agent.evaluation

migration: ## Create a migration: make migration m="add securities"
	docker compose run --rm backend alembic revision --autogenerate -m "$(m)"

mobile: ## Start the Expo dev server for iOS and Android (runs on the host)
	cd apps/mobile && npm install && npx expo start

web: ## Start the web app at http://localhost:8081 (runs on the host)
	cd apps/mobile && npm install && npx expo start --web

apk: ## Build an installable Android APK on EAS (signed in with `npx eas-cli login`)
	cd apps/mobile && npx eas-cli build --platform android --profile preview
