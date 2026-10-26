# Всё в Docker: make up (нужен .env с CONTACT_EMAIL — см. .env.example).
# Локальная разработка без Docker: embedded Postgres (pgserver) + uvicorn + next dev.
export PATH := $(HOME)/.local/bin:$(PATH)
UV := $(shell command -v uv || echo $(HOME)/.local/bin/uv) --directory backend
NPM := cd frontend && PATH=$(HOME)/.local/bin:$$PATH npm

PROD := docker compose -f docker-compose.yml -f docker-compose.prod.yml

.PHONY: bot-setup prod-up prod-down prod-logs prod-ps prod-backup prod-restore install devdb migrate seed sync-cities ingest dedup-rebuild refresh deactivate worker api web test lint fmt up down logs

up:  ## поднять всё в Docker: http://localhost:3000, API — http://localhost:8000/docs
	docker compose up --build -d
	@echo "Сайт: http://localhost:3000   API: http://localhost:8000/docs"

down:
	docker compose down

logs:  ## логи API и воркера (сбор по источникам)
	docker compose logs -f api worker

# --- продакшен на сервере (нужен .env с DOMAIN, ACME_EMAIL, POSTGRES_PASSWORD) ---
prod-up:  ## собрать и поднять всё с HTTPS на https://$$DOMAIN
	$(PROD) up -d --build
	$(PROD) ps

prod-down:
	$(PROD) down

prod-logs:  ## логи всех сервисов (Ctrl+C — выйти)
	$(PROD) logs -f --tail=100

prod-ps:  ## состояние сервисов и их healthcheck
	$(PROD) ps

prod-backup:  ## бэкап Postgres прямо сейчас → ./backups
	$(PROD) run --rm backup now

# make prod-restore FILE=backups/vacancy_hub-20261025-030000.dump
# ВНИМАНИЕ: заменяет текущие данные в базе содержимым бэкапа
prod-restore:
	@test -n "$(FILE)" || (echo "укажи FILE=backups/....dump" && exit 1)
	$(PROD) stop api worker
	$(PROD) exec -T db pg_restore --clean --if-exists --no-owner -U vacancy -d vacancy_hub < $(FILE)
	$(PROD) start api worker

install:
	$(UV) sync
	$(NPM) install

devdb:  ## запустить локальный Postgres и напечатать DATABASE_URL
	@$(UV) run python scripts/devdb.py

migrate:
	DATABASE_URL=$$($(UV) run python scripts/devdb.py) $(UV) run alembic upgrade head

seed:
	DATABASE_URL=$$($(UV) run python scripts/devdb.py) $(UV) run python -m app.db.seed_cities

sync-cities:  ## коды городов hh.ru (area id)
	DATABASE_URL=$$($(UV) run python scripts/devdb.py) $(UV) run python -m app.ingest.sync_city_codes

# make ingest CITY=kazan Q=бариста SOURCES=trudvsem MAX=200
ingest:
	DATABASE_URL=$$($(UV) run python scripts/devdb.py) $(UV) run python -m app.ingest.cli --city $(CITY) $(if $(Q),--q "$(Q)") $(if $(SOURCES),--sources $(SOURCES)) $(if $(MAX),--max $(MAX))

dedup-rebuild:  ## пересклеить все объявления (после смены порогов DEDUP_*)
	DATABASE_URL=$$($(UV) run python scripts/devdb.py) $(UV) run python -m app.dedup.rebuild

refresh:  ## без Redis: разово обновить популярные города и частые поиски
	DATABASE_URL=$$($(UV) run python scripts/devdb.py) $(UV) run python -m app.jobs.cli popular

deactivate:  ## без Redis: скрыть объявления, которых давно нет в источниках
	DATABASE_URL=$$($(UV) run python scripts/devdb.py) $(UV) run python -m app.jobs.cli stale

bot-setup:  ## имя, описание, команды и аватарка Telegram-бота (нужен TELEGRAM_BOT_TOKEN)
	$(UV) run python -m app.bot.setup

worker:  ## воркер arq (нужен REDIS_URL)
	$(UV) run arq app.jobs.worker.WorkerSettings

api:
	DATABASE_URL=$$($(UV) run python scripts/devdb.py) $(UV) run uvicorn app.main:app --reload --port 8000

web:  ## фронтенд на http://localhost:3000 (API должен быть запущен: make api)
	$(NPM) run dev

test:
	$(UV) run pytest -q
	$(NPM) test

lint:
	$(UV) run ruff check app tests scripts
	$(UV) run ruff format --check app tests scripts
	$(UV) run mypy app scripts
	$(NPM) run lint
	$(NPM) run typecheck

fmt:
	$(UV) run ruff format app tests scripts
	$(UV) run ruff check --fix app tests scripts
