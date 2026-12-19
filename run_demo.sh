#!/usr/bin/env bash
# Demonstration mode (separate from the frozen evaluation): seeds demo/state/kg_demo.sqlite from the
# synthetic dev set and recorded dev-run outputs, then starts the Ukrainian UI with the local models.
#   ./run_demo.sh            # http://localhost:8501 (microphone recording works on localhost)
#   ./run_demo.sh --lan      # listen on all interfaces for a phone on the same Wi-Fi (see MOBILE_ACCESS.md)
#   ./run_demo.sh --lan --https   # self-signed HTTPS (demo/certs), needed for the microphone on a phone
#   ./run_demo.sh --reset    # re-seed the research demo database: refused while demo/state/ exists unless
#                            # KG_CONFIRM_RESEARCH_DEMO_RESET=yes (the old folder is then moved, never deleted)
#   ./run_demo.sh --defence  # version 1.1 defence demonstration: separate disposable database demo/state_defence/
#                            # (hydraulic press scenario, process owner approval, management analytics)
#   ./run_demo.sh --defence --reset   # reset ONLY the disposable defence database
#   KG_LIVE_MODELS=0 ./run_demo.sh   # without loading models (browsing only)
#   runtime locations: runtime_env.sh and RUNTIME_ENVIRONMENT.md (KG_RUNTIME, KG_VENV, HF_HOME, KG_WHISPER_DIR)
set -euo pipefail
KG_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$KG_DIR/runtime_env.sh"   # KG_RUNTIME, KG_VENV, HF_HOME, KG_WHISPER_DIR (permanent runtime outside the repository)
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
export TOKENIZERS_PARALLELISM=false
PY="$KG_VENV/bin/python"
[ -x "$PY" ] || { echo "venv missing: run ./setup_env.sh first"; exit 2; }
ADDR=localhost; HTTPS=0; RESET=0; DEFENCE=0; PORT="${KG_PORT:-8501}"
for a in "$@"; do
  case "$a" in
    --lan) ADDR=0.0.0.0 ;;
    --https) HTTPS=1 ;;
    --reset) RESET=1 ;;
    --defence) DEFENCE=1 ;;
  esac
done
cd "$KG_DIR"
if [ "$DEFENCE" = 1 ]; then
  # окрема одноразова база; дослідницька демонстраційна база demo/state/ не відкривається і не скидається
  if [ "$RESET" = 1 ] || [ ! -f demo/state_defence/kg_defence.sqlite ]; then
    "$PY" -I demo/seed_defence.py
  fi
  export KG_DB="$KG_DIR/demo/state_defence/kg_defence.sqlite" KG_DEMO=1 KG_DEFENCE=1 KG_APPROVAL_MODE=owner
  export KG_LIVE_MODELS="${KG_LIVE_MODELS:-1}" KG_MEDIA_DIR="$KG_DIR/demo/state_defence/media_uploads"
  export KG_RUN_DIR="$KG_DIR/demo/state_defence"
else
  if [ "$RESET" = 1 ] || [ ! -f demo/state/kg_demo.sqlite ]; then
    "$PY" -I demo/seed_demo.py
  fi
  export KG_DB="$KG_DIR/demo/state/kg_demo.sqlite" KG_DEMO=1 KG_LIVE_MODELS="${KG_LIVE_MODELS:-1}"
  export KG_MEDIA_DIR="$KG_DIR/demo/state/media_uploads" KG_RUN_DIR="$KG_DIR/demo/state"
fi
SSL=()
if [ "$HTTPS" = 1 ]; then
  mkdir -p demo/certs
  if [ ! -f demo/certs/key.pem ]; then
    IP="$(ipconfig getifaddr en0 2>/dev/null || echo 127.0.0.1)"
    openssl req -x509 -newkey rsa:2048 -nodes -days 30 -keyout demo/certs/key.pem -out demo/certs/cert.pem \
      -subj "/CN=knowledge-guardian-demo" -addext "subjectAltName=IP:${IP},DNS:localhost"
  fi
  SSL=(--server.sslCertFile demo/certs/cert.pem --server.sslKeyFile demo/certs/key.pem)
fi
if [ "$ADDR" = 0.0.0.0 ]; then
  echo "Open on a phone in the same Wi-Fi: http$([ "$HTTPS" = 1 ] && echo s)://$(ipconfig getifaddr en0 2>/dev/null || echo '<Mac IP>'):$PORT"
fi
exec "$PY" -m streamlit run app/streamlit_app.py --server.address "$ADDR" --server.port "$PORT" \
  --server.headless true --browser.gatherUsageStats false --theme.base light --theme.primaryColor "#1E3A5F" --client.toolbarMode viewer \
  --server.maxUploadSize 500 ${SSL[@]+"${SSL[@]}"}
