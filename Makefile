# Garissa flood radar. `make help` lists targets.
SHELL := /bin/bash
VENV ?= .venv
BIN := $(VENV)/bin
export DATA_DIR ?= data

.PHONY: help install test lint verify run calibrate unosat docker docker-run

help:  ## Show targets
	@grep -E '^[a-z-]+:.*##' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-12s %s\n", $$1, $$2}'

install:  ## Create .venv with the pinned packages (Python 3.12 or newer)
	python3 -m venv $(VENV)
	$(BIN)/pip install -q -r requirements.lock
	$(BIN)/pip install -q --no-deps -e .

test:  ## Unit and end-to-end tests on a synthetic valley, no network
	$(BIN)/python -m pytest -q

lint:  ## Ruff
	$(BIN)/ruff check src tests

verify:  ## Compare the committed scene catalogue with the public buckets
	$(BIN)/garissa-flood verify

run:  ## Everything: read scenes, map, measure, check, report (about 5 GB of disk)
	$(BIN)/garissa-flood all

calibrate:  ## Repeat the rule search on the northern zone and compare with the config
	$(BIN)/garissa-flood calibrate

unosat:  ## Download the two UNOSAT maps (57 MB each) and score against them
	$(BIN)/garissa-flood fetch-unosat
	$(BIN)/garissa-flood unosat

docker:  ## Build the image
	docker build -f docker/Dockerfile -t garissa-flood-radar .

docker-run:  ## Run everything in the container
	mkdir -p data
	docker run --rm --user $$(id -u):$$(id -g) -v $(CURDIR)/data:/app/data -v $(CURDIR)/docs:/app/docs garissa-flood-radar all
