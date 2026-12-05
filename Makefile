.PHONY: setup data test lint

setup:
	uv sync
data:
	uv run python scripts/download_data.py
test:
	uv run pytest -q
lint:
	uv run ruff check .
