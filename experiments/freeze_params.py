"""Freeze the tuned parameters before the evaluation run.

Writes config/FROZEN_CONFIG_SHA256.txt with the UTC time and the SHA-256 of
config/frozen_params.json and app/kg/prompts.py. run_all.py refuses to run on the
eval split if these files change afterwards."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "app"))
from kg import config as kgconfig  # noqa: E402

FILES = ["config/frozen_params.json", "app/kg/prompts.py"]


def main():
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    p = ROOT / "config" / "frozen_params.json"
    d = json.loads(p.read_text(encoding="utf-8"))
    d["status"] = f"frozen {now} (tuned on datasets/dev only; see research/EXPERIMENT_PROTOCOL.md)"
    p.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = [f"# frozen_at {now}", "# sha256  path (relative to 07_Knowledge_Guardian)"]
    for f in FILES:
        lines.append(f"{kgconfig.sha256_file(ROOT / f)}  {f}")
    (ROOT / "config" / "FROZEN_CONFIG_SHA256.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
