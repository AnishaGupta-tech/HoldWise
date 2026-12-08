.PHONY: setup data test lint contracts contracts-live api api-live web user token mock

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
contracts-live:
	PYTHONPATH=backend:. uv run python backend/export_contracts.py --live
api-live:
	PYTHONPATH=. ENGINE=model uv run uvicorn --app-dir backend app.main:app --port 8000
api:
	uv run uvicorn --app-dir backend app.main:app --reload --port 8000
web:
	cd frontend && npm run dev
user:
	PYTHONPATH=backend uv run python -m app.users add $(NAME) $(ROLE)
token:
	@PYTHONPATH=backend uv run python -m app.users token $(NAME)
mock:
	uv run uvicorn --app-dir backend app.tbo.mock:app --port 8100
