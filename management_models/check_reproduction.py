# -*- coding: utf-8 -*-
"""Recompute the management models and compare the outputs with the reference outputs.

Usage: python3 -I management_models/check_reproduction.py
Runs run_ch3.py, expand_ch3.py and practical_validation_v4.py in this order (standard library only;
they write to management_models/out/)
and compares every output file with management_models/reference/ (JSON by value, other files byte by byte).
Exit code 0 if all outputs are identical to the references.
"""
import json
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT, REF = HERE / "out", HERE / "reference"


def same(a, b):
    if a.suffix == ".json":
        return json.loads(a.read_text(encoding="utf-8")) == json.loads(b.read_text(encoding="utf-8"))
    return a.read_bytes() == b.read_bytes()


def main():
    steps = [["run_ch3.py"],
             ["expand_ch3.py", str(OUT / "ch3_results.json"), "--out", str(OUT / "v3")],
             ["practical_validation_v4.py"]]
    for step in steps:
        r = subprocess.run([sys.executable, "-I", str(HERE / step[0])] + step[1:], capture_output=True, text=True)
        print("%s: exit %d" % (step[0], r.returncode))
        if step[0] == "expand_ch3.py" and r.returncode == 0:
            # the recorded log of this step is its console output
            (OUT / "v3" / "expand_log.txt").write_text(r.stdout, encoding="utf-8")
        if r.returncode:
            print(r.stderr[-2000:])
            return 1
    refs = sorted(p for p in REF.rglob("*") if p.is_file())
    bad = [p.relative_to(REF).as_posix() for p in refs
           if not (OUT / p.relative_to(REF)).exists() or not same(OUT / p.relative_to(REF), p)]
    print("reference files: %d, identical: %d, different or missing: %s" % (len(refs), len(refs) - len(bad), bad))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
