.PHONY: setup data test lint contracts api web

setup:
	uv sync
data:
	uv run python scripts/download_data.py
test:
	uv run pytest -q
lint:
	uv run ruff check .
contracts:
	PYTHONPATH=backend uv run python backend/export_contracts.py
api:
	uv run uvicorn --app-dir backend app.main:app --reload --port 8000
web:
	cd frontend && npm run dev
