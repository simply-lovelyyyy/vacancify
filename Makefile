# Локальная разработка без Docker: embedded Postgres (pgserver) + uvicorn.
# С Docker: make up (появится на этапе 6).
export PATH := $(HOME)/.local/bin:$(PATH)
UV := $(shell command -v uv || echo $(HOME)/.local/bin/uv) --directory backend
NPM := cd frontend && PATH=$(HOME)/.local/bin:$$PATH npm

.PHONY: install devdb migrate seed sync-cities ingest dedup-rebuild api web test lint fmt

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
