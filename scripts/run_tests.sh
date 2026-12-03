#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
unset COINGECKO_API_KEY
export TZ=UTC LANG=C.UTF-8
exec "${TOKEN_THESIS_TEST_PYTHON:-.venv/bin/python}" -m pytest "$@"
