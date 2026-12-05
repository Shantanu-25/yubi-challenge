.PHONY: test simulate benchmark up down build-frontend

test:
	.\venv\Scripts\pytest.exe backend/tests

simulate:
	.\venv\Scripts\python.exe scripts/run_simulation.py --seed 42 --days 504 --clients 50

benchmark:
	.\venv\Scripts\python.exe scripts/benchmark.py

build-frontend:
	cd frontend && npm run build

up:
	docker compose up --build

down:
	docker compose down -v
