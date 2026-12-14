#!/usr/bin/env bash
# One command: unit and integration tests, then the full experiment suite on the frozen eval set,
# then the UI screenshots from the eval run state. Usage: ./run_experiments.sh [--split dev]
set -uo pipefail
KG_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$KG_DIR/runtime_env.sh"   # KG_RUNTIME, KG_VENV, HF_HOME, PLAYWRIGHT_BROWSERS_PATH, KG_WHISPER_DIR
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TOKENIZERS_PARALLELISM=false
PY="$KG_VENV/bin/python"
[ -x "$PY" ] || { echo "venv missing: run ./setup_env.sh first"; exit 2; }
cd "$KG_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p results/test_logs
echo "== tests (software checks, separate from the scientific evaluation)"
"$PY" -I -m pytest -q -p no:cacheprovider tests 2>&1 | tee "results/test_logs/pytest_${STAMP}.log"
TEST_STATUS=${PIPESTATUS[0]}
echo "== experiment suite"
"$PY" -I experiments/run_all.py "$@"
RUN_STATUS=$?
if [ "${1:-}" != "--split" ] && [ "${KG_SKIP_SCREENSHOTS:-0}" != "1" ]; then
  echo "== screenshots of the UI populated with the eval run state"
  "$PY" -I experiments/screenshots.py || echo "screenshots step failed (see output)"
fi
echo "tests exit=$TEST_STATUS, suite exit=$RUN_STATUS"
exit $(( TEST_STATUS != 0 || RUN_STATUS != 0 ))
