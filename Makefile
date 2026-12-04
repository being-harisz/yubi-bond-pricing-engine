PYTHON ?= python

.PHONY: install test lint run demo

install:
	$(PYTHON) -m pip install --require-hashes -r requirements.lock

test:
	$(PYTHON) -m pytest --cov=src/bond_engine --cov-report=term-missing

lint:
	$(PYTHON) -m ruff check .
	$(PYTHON) -m ruff format --check .

run:
	docker build -t bond-engine .
	docker run --rm bond-engine

demo:
	$(PYTHON) -m bond_engine.cli demo
