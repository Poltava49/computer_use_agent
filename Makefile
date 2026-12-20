UV := uv run --locked
.PHONY: setup check format lint types unit integration coverage security

setup:
	uv sync --locked

format:
	$(UV) ruff format src tests

lint:
	$(UV) ruff format --check src tests
	$(UV) ruff check src tests
	$(UV) rumdl check README.md AGENTS.md specs .github
	@if test -f .env.example; then $(UV) dotenv-linter .env.example; fi

types:
	$(UV) mypy src tests

unit:
	$(UV) pytest -q tests/unit

integration:
	$(UV) pytest -q tests/integration

coverage:
	$(UV) pytest -q --cov --cov-report=term-missing tests

security:
	$(UV) bandit -q -r src
	@set -eu; file=$$(mktemp); trap 'rm -f "$$file"' EXIT; \
	uv export --locked --no-emit-project --format requirements-txt --output-file "$$file" >/dev/null; \
	$(UV) pip-audit --strict --disable-pip --require-hashes -r "$$file"

check: setup lint types unit integration coverage security
