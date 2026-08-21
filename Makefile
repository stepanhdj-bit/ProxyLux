.PHONY: dev test up down migrate logs backup shell fmt

# Локальная разработка (бот long-polling, SQLite)
dev:
	cd backend && .venv/bin/python -m app.bot

# Тесты
test:
	cd backend && .venv/bin/python -m pytest -q

# Полный стек (Docker)
up:
	docker compose up -d --build

down:
	docker compose down

# Миграции (в контейнере)
migrate:
	docker compose exec api alembic upgrade head

# Логи
logs:
	docker compose logs -f api worker

# Бэкап PostgreSQL
backup:
	./scripts/backup.sh

# Shell в api-контейнере
shell:
	docker compose exec api bash
