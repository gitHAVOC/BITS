# Common tasks. Override the interpreter with `make PYTHON=python3.12 install`.
PYTHON ?= python3
VENV   ?= .venv
PY     := $(VENV)/bin/python

ifneq (,$(wildcard .env))
include .env
export
endif

.PHONY: help install test lint coverage docs format console-install console-build console-test console-dev console-stack console-stack-auth run-api run-api-dev run-sample run-flow benchmark benchmark-quick clean

help:
	@echo "install     create $(VENV) and install runtime + dev dependencies"
	@echo "test        run the full pytest suite"
	@echo "lint        ruff check, ruff format --check, mypy, generated-docs check"
	@echo "coverage    pytest with coverage (fails under 85%)"
	@echo "docs        regenerate docs/API.md and docs/DATABASE.md"
	@echo "format      apply ruff formatting and safe fixes"
	@echo "run-api     start the framework API on :8000 (API keys required)"
	@echo "run-api-dev start it in the development profile (AUTH_ENABLED=false)"
	@echo "run-sample  start the sample application on :9000"
	@echo "run-flow    register a sample change, validate, deploy and roll back (services must run)"
	@echo "benchmark   Experiments A, B, C: 30 changes per tier, seed 42 (about an hour)"
	@echo "            override with BENCH_ARGS='--runs 10 --seed 7'"
	@echo "benchmark-quick  2 changes per tier (CI smoke, about 3 minutes)"
	@echo "console-stack    API (jobs on, auth off) + sample app for the test console"
	@echo "console-install / console-build / console-test / console-dev   frontend tasks"

$(PY):
	$(PYTHON) -m venv $(VENV)
	$(PY) -m pip install --upgrade pip

install: $(PY)
	$(PY) -m pip install -r requirements.txt -r requirements-dev.txt

test: $(PY)
	$(PY) -m pytest

lint: $(PY)
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	$(PY) -m mypy app scripts
	$(PY) scripts/gen_docs.py --check

coverage: $(PY)
	$(PY) -m pytest --cov --cov-report=term --cov-fail-under=85

docs: $(PY)
	$(PY) scripts/gen_docs.py

format: $(PY)
	$(PY) -m ruff check --fix .
	$(PY) -m ruff format .

run-api: $(PY)
	$(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

run-api-dev: $(PY)
	AUTH_ENABLED=false $(PY) -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload

run-sample: $(PY)
	$(PY) -m uvicorn sample_app.main:app --host 127.0.0.1 --port 9000

run-flow: $(PY)
	$(PY) scripts/demo_flow.py

BENCH_ARGS ?= --runs 30 --seed 42

benchmark: $(PY)
	$(PY) scripts/benchmark.py $(BENCH_ARGS)

# --- Test console (frontend/: React + TypeScript + Vite; needs Node 20.19+ or 22.12+) ---
console-install:
	cd frontend && npm ci

console-build:
	cd frontend && npm run build

console-test:
	cd frontend && npm run typecheck && npm test

console-dev:
	cd frontend && npm run dev

console-stack: $(PY)
	$(PY) scripts/dev_stack.py

console-stack-auth: $(PY)
	$(PY) scripts/dev_stack.py --auth

benchmark-quick: $(PY)
	$(PY) scripts/benchmark.py --quick

clean:
	rm -rf .pytest_cache .ruff_cache .mypy_cache htmlcov .coverage
