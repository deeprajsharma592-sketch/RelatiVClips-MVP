# RelatiV — one pipeline. Run from the repo root.
#   make deploy     full deploy (pull → build → up → health gate → smoke)
#   make check      preflight only, changes nothing
#   make health     stack health report
#   make logs       follow all logs
#   make restart    restart app containers (no rebuild)
#   make ps         container status
#   make backup     dump the Postgres volume to ./backups/
#   make shell      shell into the backend container

SHELL := /usr/bin/env bash

.PHONY: deploy check health logs logs-backend logs-frontend restart ps backup shell down

deploy:
	./scripts/deploy.sh

check:
	./scripts/deploy.sh --check

health:
	./scripts/healthcheck.sh

logs:
	docker compose logs -f --tail=100 --no-color

logs-backend:
	docker compose logs -f --tail=200 --no-color backend

logs-frontend:
	docker compose logs -f --tail=200 --no-color frontend

restart:
	docker compose restart backend frontend caddy
	./scripts/healthcheck.sh

ps:
	docker compose ps

down:
	docker compose down

shell:
	docker compose exec backend sh

backup:
	@mkdir -p backups
	@docker compose exec -T db pg_dump -U relativ_admin -d relativ_db \
		| gzip > "backups/relativ-db-$$(date -u +%Y%m%dT%H%M%SZ).sql.gz"
	@ls -lh backups | tail -3

# ── bare-metal (no Docker) ────────────────────────────────────────────────
.PHONY: start stop stack-status stack-logs deploy-bare autostart

start:
	./scripts/stack.sh start

stop:
	./scripts/stack.sh stop

stack-status:
	./scripts/stack.sh status

stack-logs:
	./scripts/stack.sh logs

deploy-bare:
	./scripts/deploy.sh --bare

autostart:
	./scripts/stack.sh install-cron
