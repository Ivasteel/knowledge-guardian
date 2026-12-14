"""Supplementary condition "cloud model comparison" (authorised by the author on 11.12.2026 for
synthetic research data only). The authorised interface is the Claude Code CLI in headless
mode, run from an empty working directory outside the workspace so that no project files
are loaded (default: kg.config.CLOUD_WORKDIR, i.e. $KG_CLOUD_WORKDIR or <KG_RUNTIME>/cloud_workdir,
created on demand); built-in tools are disabled and the frozen prompts are passed unchanged.

The class has the same chat() interface as kg.llm.LocalLLM, so the same structuring and
assistant code is used. Every call (prompt, raw CLI JSON, response) is logged verbatim."""
from __future__ import annotations

import json
import subprocess
import threading
import time
from pathlib import Path

from kg import config as kgconfig
from kg import db

CLI = "/opt/homebrew/bin/claude"


class CloudLLM:
    def __init__(self, model="claude-sonnet-5-5", workdir=None,
                 log_path=None, max_budget_usd=0.5, timeout=300):
        self.model = model
        self.workdir = Path(workdir) if workdir else kgconfig.CLOUD_WORKDIR
        self.workdir.mkdir(parents=True, exist_ok=True)
        if any(self.workdir.iterdir()):
            raise RuntimeError(f"working directory {self.workdir} must be empty")
        self.log_path = Path(log_path) if log_path else None
        self.max_budget_usd = max_budget_usd
        self.timeout = timeout
        self.calls = 0
        self.cost_usd = 0.0
        self.model_ids = set()
        self._lock = threading.Lock()
        r = subprocess.run([CLI, "--version"], capture_output=True, text=True, timeout=60)
        self.cli_version = r.stdout.strip()

    def info(self):
        return {"model_id": self.model, "model_ids_reported": sorted(self.model_ids), "backend": "Claude Code CLI headless",
                "cli_version": self.cli_version, "decoding": "service default (temperature not settable via CLI)",
                "tools": "disabled (--tools '')", "workdir": str(self.workdir)}

    def chat(self, system: str, user: str, max_tokens: int, purpose: str, meta: dict | None = None) -> dict:
        cmd = [CLI, "-p", user, "--system-prompt", system, "--tools", "", "--strict-mcp-config",
               "--output-format", "json", "--model", self.model, "--no-session-persistence",
               "--max-budget-usd", str(self.max_budget_usd)]
        t0 = time.perf_counter()
        try:
            r = subprocess.run(cmd, cwd=str(self.workdir), capture_output=True, text=True, timeout=self.timeout)
            raw_out, raw_err, code = r.stdout, r.stderr, r.returncode
        except subprocess.TimeoutExpired as e:
            raw_out, raw_err, code = (e.stdout or ""), "timeout", -1
        secs = time.perf_counter() - t0
        parsed, text, usage = None, "", {}
        try:
            parsed = json.loads(raw_out)
            text = parsed.get("result", "") or ""
            usage = parsed.get("modelUsage", {}) or {}
        except (json.JSONDecodeError, TypeError, ValueError):
            parsed = None
        with self._lock:
            self.calls += 1
            if isinstance(parsed, dict):
                self.model_ids.update(usage.keys())
                self.cost_usd += float(parsed.get("total_cost_usd", 0.0) or 0.0)
        out = {"ts": db.utcnow(), "purpose": purpose, "meta": meta or {}, "model_id": self.model,
               "model_usage": usage, "cli_version": self.cli_version, "params": {"max_tokens_requested": max_tokens},
               "system": system, "user": user, "response": text, "returncode": code,
               "raw_cli_json": parsed if parsed is not None else raw_out, "stderr": raw_err[-2000:],
               "seconds": round(secs, 3), "prompt_tokens": None, "generation_tokens": None,
               "finish_reason": (parsed or {}).get("subtype") if isinstance(parsed, dict) else None,
               "total_cost_usd": (parsed or {}).get("total_cost_usd") if isinstance(parsed, dict) else None}
        if self.log_path:
            with self._lock, open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(out, ensure_ascii=False, default=str) + "\n")
        return out
