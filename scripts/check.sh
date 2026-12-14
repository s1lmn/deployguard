#!/bin/sh
# Local equivalent of the verification workflow. No deployment credentials.
set -eu
cd "$(dirname "$0")/.."
if [ -x .venv/bin/python ]; then PATH="$PWD/.venv/bin:$PATH"; export PATH; fi
ruff check deployguard scripts tests
ruff format --check deployguard scripts tests
mypy deployguard scripts tests
node --check deployguard/ui/ui.js
python -m unittest discover -s tests -v
if command -v docker >/dev/null 2>&1; then
  docker compose config --quiet
  docker compose -f ops/compose.lab.yaml --profile metrics config --quiet
elif command -v docker-compose >/dev/null 2>&1; then
  docker-compose config --quiet
  docker-compose -f ops/compose.lab.yaml --profile metrics config --quiet
fi
case "${1:-}" in
  "") exit 0 ;;
  --exercise) ;;
  *) echo 'Usage: scripts/check.sh [--exercise]' >&2; exit 2 ;;
esac
if [ -e .deployguard ]; then
  echo 'Use a clean checkout. The exercise will not touch an existing workspace.' >&2; exit 1
fi
mkdir -p artifacts
export DG_INTERVAL=1 DG_GRACE=1 DG_COOLDOWN=180
trap './dg down' EXIT
./dg up
./dg up
./dg exercise --confirm TEST-LAB > artifacts/pipeline.jsonl
cat artifacts/pipeline.jsonl
./dg verify
./dg audit
cp .deployguard/public/report.json artifacts/report.json
python tests/browser.py --live
python -m tests.live
