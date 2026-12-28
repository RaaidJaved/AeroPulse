.PHONY: up down restart build logs ps scale-workers burst replay inject-bad seed test clean

up:
	docker compose up -d

build:
	docker compose up --build -d

down:
	docker compose down

restart:
	docker compose restart

logs:
	docker compose logs -f

scale-workers:
	docker compose up -d --scale worker=4

burst:
	python scripts/burst_batches.py --count 50

replay:
	python scripts/replay_batch.py

inject-bad:
	python scripts/inject_bad_batch.py

seed:
	python scripts/seed_demo_data.py

test:
	pytest tests/ -v

clean:
	docker compose down -v
