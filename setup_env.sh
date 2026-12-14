#!/usr/bin/env bash
# Create or update the permanent runtime outside the repository (see RUNTIME_ENVIRONMENT.md):
#   venv, Hugging Face model cache, Playwright browsers under $KG_RUNTIME
#   (default "$HOME/Library/Application Support/KnowledgeGuardian"); whisper checkpoint in $KG_WHISPER_DIR.
# Idempotent: an existing venv is reused, packages already at the locked version are not reinstalled,
# models and browsers are downloaded only if absent. Network is needed only for what is missing.
# Models: pinned Hugging Face revisions, safetensors only, no trust_remote_code; generic User-Agent.
set -euo pipefail
KG_DIR="$(cd "$(dirname "$0")" && pwd)"
source "$KG_DIR/runtime_env.sh"
export HF_HUB_DISABLE_TELEMETRY=1
echo "runtime root: $KG_RUNTIME"
mkdir -p "$KG_RUNTIME"

if [ ! -x "$KG_VENV/bin/python" ]; then
  # self-contained venv (no --system-site-packages): every package comes from requirements.lock.txt
  "$KG_PYTHON" -I -m venv "$KG_VENV"
fi
"$KG_VENV/bin/python" -I -m pip install --disable-pip-version-check --no-input -r "$KG_DIR/requirements.lock.txt"
"$KG_VENV/bin/python" -I -m pip check
# Chromium for the screenshot scripts (skipped by Playwright if already installed in PLAYWRIGHT_BROWSERS_PATH)
"$KG_VENV/bin/python" -I -m playwright install chromium

# models at the pinned revisions, downloaded only if the snapshot is absent (afterwards everything runs offline)
"$KG_VENV/bin/python" -I - <<'PY'
import os
from pathlib import Path
UA = "academic-reference-checker/1.0 (generic client)"
hub = Path(os.environ["HF_HOME"]) / "hub"
models = [
    ("mlx-community/Qwen2.5-7B-Instruct-4bit", "c26a38f6a37d0a51b4e9a1eb3026530fa35d9fed",
     ["*.safetensors", "*.json", "tokenizer*", "*.txt", "LICENSE*", "README*"],
     ["config.json", "model.safetensors", "model.safetensors.index.json", "tokenizer.json", "tokenizer_config.json"]),
    ("intfloat/multilingual-e5-base", "d128750597153bb5987e10b1c3493a34e5a4502a",
     ["model.safetensors", "*.json", "sentencepiece.bpe.model", "tokenizer*", "1_Pooling/*", "LICENSE*", "README*"],
     ["config.json", "model.safetensors", "modules.json", "sentencepiece.bpe.model", "tokenizer.json", "1_Pooling/config.json"]),
]
for repo, rev, pats, needed in models:
    snap = hub / ("models--" + repo.replace("/", "--")) / "snapshots" / rev
    if all((snap / f).exists() for f in needed):
        print("model present, not downloaded:", snap)
        continue
    from huggingface_hub import snapshot_download
    print("downloading", repo, rev)
    print(snapshot_download(repo, revision=rev, allow_patterns=pats, user_agent=UA))
PY
# whisper medium checkpoint: whisper._download verifies the SHA-256 embedded in the URL and downloads only
# if the file is absent or corrupt
mkdir -p "$KG_WHISPER_DIR"
"$KG_VENV/bin/python" -I - <<'PY'
import os, urllib.request
import whisper
opener = urllib.request.build_opener()
opener.addheaders = [("User-Agent", "academic-reference-checker/1.0 (generic client)")]
urllib.request.install_opener(opener)
root, url = os.environ["KG_WHISPER_DIR"], whisper._MODELS["medium"]
target = os.path.join(root, os.path.basename(url))
print("whisper medium present, checking SHA-256:" if os.path.isfile(target) else "downloading whisper medium to", target)
whisper._download(url, root, False)
PY
# offline verification of packages, model files (content hashes), whisper checkpoint and browsers
"$KG_VENV/bin/python" -I "$KG_DIR/check_runtime.py"
echo "environment ready: $KG_VENV (HF_HOME=$HF_HOME, KG_WHISPER_DIR=$KG_WHISPER_DIR)"
