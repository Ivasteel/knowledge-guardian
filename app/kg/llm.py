"""Local open-weight generation with mlx-lm (offline, greedy decoding).

Every call is appended verbatim (prompt and response) to a JSONL log when a log
path is set. No network access is needed after the one-time model download.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path

from . import db

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")


class LocalLLM:
    def __init__(self, model_path: str | Path, model_id: str, revision: str, seed: int = 0,
                 log_path: str | Path | None = None):
        import mlx.core as mx
        from mlx_lm import load
        self.mx = mx
        self.model_id = model_id
        self.revision = revision
        self.seed = seed
        t0 = time.perf_counter()
        self.model, self.tokenizer = load(str(model_path))
        self.load_seconds = time.perf_counter() - t0
        self.log_path = Path(log_path) if log_path else None
        self._lock = threading.Lock()
        self.calls = 0

    def info(self) -> dict:
        return {"model_id": self.model_id, "revision": self.revision, "backend": "mlx-lm",
                "decoding": "greedy (temperature 0)", "seed": self.seed}

    def set_log(self, path):
        self.log_path = Path(path) if path else None

    def chat(self, system: str, user: str, max_tokens: int, purpose: str, meta: dict | None = None) -> dict:
        from mlx_lm import stream_generate
        from mlx_lm.sample_utils import make_sampler
        messages = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        prompt = self.tokenizer.apply_chat_template(messages, add_generation_prompt=True, tokenize=False)
        sampler = make_sampler(temp=0.0)
        with self._lock:
            self.mx.random.seed(self.seed)
            t0 = time.perf_counter()
            text = ""
            last = None
            for resp in stream_generate(self.model, self.tokenizer, prompt=prompt,
                                        max_tokens=max_tokens, sampler=sampler):
                text += resp.text
                last = resp
            secs = time.perf_counter() - t0
            self.calls += 1
        out = {
            "ts": db.utcnow(), "purpose": purpose, "meta": meta or {},
            "model_id": self.model_id, "revision": self.revision,
            "params": {"max_tokens": max_tokens, "temperature": 0.0, "seed": self.seed},
            "system": system, "user": user, "response": text,
            "prompt_tokens": getattr(last, "prompt_tokens", None),
            "generation_tokens": getattr(last, "generation_tokens", None),
            "finish_reason": getattr(last, "finish_reason", None),
            "prompt_tps": getattr(last, "prompt_tps", None),
            "generation_tps": getattr(last, "generation_tps", None),
            "seconds": round(secs, 3),
        }
        if self.log_path:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(out, ensure_ascii=False) + "\n")
        return out


def extract_json(text: str):
    """Parse the first JSON object or array in a model response.

    Returns (obj, status) where status is 'ok', 'repaired' or 'failed'. Repairs are
    limited to removing code fences, trailing commas and closing truncated brackets.
    """
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*", "", t)
    t = re.sub(r"\s*```\s*$", "", t)
    start = min([i for i in (t.find("{"), t.find("[")) if i >= 0], default=-1)
    if start < 0:
        return None, "failed"
    t = t[start:]
    try:
        obj, end = json.JSONDecoder().raw_decode(t)
        return obj, "ok"
    except json.JSONDecodeError:
        pass
    s = re.sub(r",\s*([}\]])", r"\1", t)
    try:
        obj, end = json.JSONDecoder().raw_decode(s)
        return obj, "repaired"
    except json.JSONDecodeError:
        pass
    # close truncated output: drop the incomplete last element, then balance brackets
    stack, in_str, esc, last_ok = [], False, False, 0
    for i, ch in enumerate(s):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]":
            if stack:
                stack.pop()
            last_ok = i + 1
        elif ch == ",":
            last_ok = i
    cand = s[:last_ok] if last_ok else s
    cand = re.sub(r",\s*$", "", cand)
    # recompute stack for the candidate
    stack, in_str, esc = [], False, False
    for ch in cand:
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        if ch == '"':
            in_str = True
        elif ch in "{[":
            stack.append(ch)
        elif ch in "}]" and stack:
            stack.pop()
    if in_str:
        cand += '"'
    closing = "".join("}" if c == "{" else "]" for c in reversed(stack))
    try:
        obj = json.loads(re.sub(r",\s*([}\]])", r"\1", cand + closing))
        return obj, "repaired_truncated"
    except json.JSONDecodeError:
        return None, "failed"
