# make demo     open the control panel (no key, no account)
# make test     every test (browser tests are skipped if no browser is installed)
# make bench    rebuild every file in results/ and the tables made from them
# make lint     check style and that the tables match the result files
# make record   re-record the screenshot, video and static replay (needs a clean checkout)
PYTHON ?= python3
PY := .venv/bin/python

.PHONY: demo test bench lint record browser
demo: .venv/ready
	$(PY) -m lma console

test: .venv/dev
	$(PY) -m pytest -q

bench: .venv/dev
	$(PY) -m lma.evidence
	$(PY) -m scripts.tables

lint: .venv/dev
	$(PY) -m ruff check .
	$(PY) -m scripts.tables --check

record: browser
	$(PY) -m scripts.record_demo

browser: .venv/dev
	$(PY) -m playwright install chromium

.venv/ready: requirements.txt
	@$(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 13))' || (echo "Python 3.13 or newer is needed" && exit 1)
	$(PYTHON) -m venv .venv
	$(PY) -m pip install -q -r requirements.txt
	touch $@

.venv/dev: .venv/ready requirements-dev.txt
	$(PY) -m pip install -q -r requirements-dev.txt
	touch $@
