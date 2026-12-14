# Knowledge Guardian runtime locations, outside the repository (see RUNTIME_ENVIRONMENT.md).
# Sourced by setup_env.sh, run_demo.sh and run_experiments.sh; can also be sourced in a shell:
#   source ./runtime_env.sh && "$KG_VENV/bin/python" -I ...
# One root (KG_RUNTIME); every location can be overridden by its own variable. Paths contain spaces:
# always quote them. Python counterpart: app/kg/config.py.
KG_RUNTIME="${KG_RUNTIME:-}"
if [ -z "$KG_RUNTIME" ] && [ -n "${KG_SCRATCH:-}" ]; then
  # deprecated: layout of the first, temporary build (<KG_SCRATCH>/kgvenv, hf_home, ms-playwright)
  echo "runtime_env.sh: KG_SCRATCH is deprecated, using the old layout under $KG_SCRATCH" >&2
  KG_VENV="${KG_VENV:-$KG_SCRATCH/kgvenv}"
  HF_HOME="${HF_HOME:-$KG_SCRATCH/hf_home}"
  PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$KG_SCRATCH/ms-playwright}"
fi
KG_RUNTIME="${KG_RUNTIME:-$HOME/Library/Application Support/KnowledgeGuardian}"
KG_VENV="${KG_VENV:-$KG_RUNTIME/venv}"
HF_HOME="${HF_HOME:-$KG_RUNTIME/hf_home}"
PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-$KG_RUNTIME/ms-playwright}"
# whisper checkpoints: openai-whisper's own default directory unless overridden
KG_WHISPER_DIR="${KG_WHISPER_DIR:-${XDG_CACHE_HOME:-$HOME/.cache}/whisper}"
# base interpreter used only by setup_env.sh to create the venv
KG_PYTHON="${KG_PYTHON:-$(command -v python3.12 || echo /Library/Frameworks/Python.framework/Versions/3.12/bin/python3)}"
export KG_RUNTIME KG_VENV HF_HOME PLAYWRIGHT_BROWSERS_PATH KG_WHISPER_DIR KG_PYTHON
