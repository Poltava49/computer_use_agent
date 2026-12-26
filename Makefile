UV := uv run --locked
.PHONY: setup check format lint lint-docs types unit integration coverage security

setup:
	uv sync --locked

format:
	$(UV) ruff format src tests agents

lint-docs:
	$(UV) rumdl check README.md AGENTS.md specs .github agents

lint: lint-docs
	$(UV) ruff format --check src tests agents
	$(UV) ruff check src tests agents
	@set -eu; for role in technical-writer architect developer tester reviewer integrator; do \
		test -s "agents/$$role/INSTRUCTIONS.md"; \
		test -s "agents/$$role/TOOLS.md"; \
	done
	$(UV) python -m agents integrator agents/example.json
	@if test -f .env.example; then $(UV) dotenv-linter .env.example; fi

types:
	$(UV) mypy src tests agents

unit:
	$(UV) pytest -q tests/unit

integration:
	$(UV) pytest -q tests/integration

coverage:
	$(UV) pytest -q --cov --cov-report=term-missing tests

security:
	$(UV) bandit -q -r src agents
	@set -eu; file=$$(mktemp); trap 'rm -f "$$file"' EXIT; \
	uv export --locked --no-emit-project --format requirements-txt --output-file "$$file" >/dev/null; \
	$(UV) pip-audit --strict --disable-pip --require-hashes -r "$$file"

check: setup lint types unit integration coverage security
