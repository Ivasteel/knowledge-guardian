# -*- coding: utf-8 -*-
"""Ресурси демонстрації для захисту (версія 1.1): синтетичний голосовий запис і записаний вихід локальних моделей.

Запуск (після source ./runtime_env.sh): "$KG_VENV/bin/python" -I demo/prepare_defence_assets.py [--record]
- press_voice.wav: розповідь з press_narrative.txt, синтезована голосом macOS Lesya (синтетичне мовлення, не запис людини);
- --record: один прогін локальних моделей (whisper medium і Qwen2.5-7B-Instruct, заморожені параметри структурування)
  і збереження results у recorded_outputs.json. Ці записані виходи демонстрація показує лише тоді, коли живі моделі
  вимкнено або недоступні, з позначкою "записаний вихід локальних моделей".
Нічого з оцінювального набору і результатів експериментів не читається і не змінюється.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
ASSETS = ROOT / "demo" / "defence_assets"


def make_voice():
    from kg.media import FFMPEG, sha256
    text = (ASSETS / "press_narrative.txt").read_text(encoding="utf-8").strip()
    wav = ASSETS / "press_voice.wav"
    with tempfile.TemporaryDirectory() as td:
        aiff = Path(td) / "v.aiff"
        subprocess.run(["say", "-v", "Lesya", "-r", "175", "-o", str(aiff), text], check=True)
        subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(aiff), "-ac", "1", "-ar", "16000", str(wav)], check=True)
    return wav, sha256(wav)


def record(wav, wav_sha):
    from kg import config, structuring
    from kg.llm import LocalLLM
    from kg.media import Transcriber
    params = config.frozen_params()
    c = config.settings()["llm"]
    asr = Transcriber("medium")
    tr = asr.transcribe(wav)
    llm = LocalLLM(config.hf_snapshot_path(c["repo_id"], c["revision"]), c["repo_id"], c["revision"],
                   log_path=ASSETS / "recording_llm_calls.jsonl")
    r = structuring.structure_narrative(llm, tr["text"], title="Нетипова несправність гідравліки преса",
                                        department="Механічна дільниця", project="Б4 Планово-попереджувальний ремонт",
                                        max_tokens=params["structuring"]["max_tokens"],
                                        prompt_version=params.get("prompt_version", "p1"))
    out = {"note": "Записаний вихід локальних моделей для демонстрації без живих моделей; синтетичний голос (macOS Lesya).",
           "recorded_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "audio_sha256": wav_sha,
           "asr": asr.info(), "transcript": tr["text"], "asr_seconds": tr["seconds"], "llm": llm.info(),
           "structured": r["output"], "flags": r["flags"], "structuring_seconds": r.get("seconds")}
    (ASSETS / "recorded_outputs.json").write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    return out


if __name__ == "__main__":
    wav, h = make_voice()
    print("voice:", wav.name, h[:16])
    if "--record" in sys.argv:
        o = record(wav, h)
        print("transcript:", o["transcript"][:200])
        print("summary:", o["structured"].get("summary"))
