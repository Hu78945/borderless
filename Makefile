.PHONY: install db test test-api test-web e2e lint schema bench dev-api dev-web up

install:  ## backend venv + frontend node_modules
	cd backend && uv sync
	cd frontend && npm ci

db:  ## local Postgres: create the dev + test databases, migrate, seed (needs a running server)
	-createdb borderless
	-createdb borderless_test
	cd backend && uv run alembic upgrade head && uv run python -m borderless.seed

test: test-api test-web

test-api:  ## ruff + pytest (unit + integration against Postgres)
	cd backend && uv run ruff check . && uv run ruff format --check . && uv run pytest

test-web:  ## codegen, typecheck, lint, vitest
	cd frontend && npm run codegen && npm run typecheck && npm run lint && npm test

e2e:  ## Playwright smoke + axe against the real stack (starts API + Vite)
	cd frontend && npx playwright test

schema:  ## re-export the SDL the front end generates its types from
	cd backend && uv run python -m borderless.api.schema > schema.graphql
	cd frontend && npm run codegen

bench:  ## nested directory query, DataLoader on vs off -> reports/bench.json (re-seeds $$DATABASE_URL)
	cd backend && uv run python scripts/bench.py

dev-api:
	cd backend && uv run uvicorn --factory borderless.main:create_app --reload --port 8000

dev-web:
	cd frontend && npm run dev

up:  ## everything in Docker: Postgres, API (migrated + seeded), nginx-served UI on :8080
	docker compose up --build
