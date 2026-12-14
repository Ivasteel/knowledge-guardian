"""Run the full experiment suite end to end.

    python experiments/run_all.py                 # frozen eval set (requires datasets/eval/FROZEN)
    python experiments/run_all.py --split dev     # development run on dev data (tuning only)

Only this script reads datasets/eval/. Parameters come from config/frozen_params.json;
for the eval split the file must match the freeze record config/FROZEN_CONFIG_SHA256.txt.
Every model response is logged verbatim to <run>/llm_calls.jsonl.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import common  # noqa: E402
from common import KG_ROOT, Models, Run, environment_info, load_split, write_json  # noqa: E402
from kg import config as kgconfig  # noqa: E402


def check_freeze(split: str) -> dict:
    rec = kgconfig.FREEZE_RECORD
    out = {"freeze_record": str(rec), "exists": rec.exists()}
    if not rec.exists():
        if split == "eval":
            raise RuntimeError("config/FROZEN_CONFIG_SHA256.txt missing: freeze parameters before the eval run")
        return out
    lines = dict(l.split("  ", 1)[::-1] for l in rec.read_text(encoding="utf-8").splitlines()
                 if l and not l.startswith("#") and "  " in l)
    out["recorded"] = lines
    mism = []
    for name, h in lines.items():
        p = KG_ROOT / name.strip()
        actual = kgconfig.sha256_file(p) if p.exists() else None
        if actual != h.strip():
            mism.append({"file": name, "recorded": h, "actual": actual})
    out["mismatch"] = mism
    out["freeze_time_line"] = next((l for l in rec.read_text(encoding="utf-8").splitlines() if l.startswith("# frozen_at")), None)
    if mism and split == "eval":
        raise RuntimeError(f"frozen configuration changed after freeze: {mism}")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", default="eval", choices=["eval", "dev"])
    ap.add_argument("--only", default="A,R,B,E,F,C,D", help="comma list of A,R(review support),B,E,F,C,D")
    ap.add_argument("--run-id", default=None)
    ap.add_argument("--reuse-a", default=None, help="dev only: reuse structuring outputs of an earlier dev run")
    ap.add_argument("--cloud-comparison", default=None,
                    help="supplementary condition: path of a completed local run; runs A and E with the cloud model")
    ap.add_argument("--cloud-model", default="claude-sonnet-5-5")
    ap.add_argument("--posthoc-markup", default=None,
                    help="post-hoc diagnostic of assistant answers of a completed run (primary metrics unchanged)")
    args = ap.parse_args(argv)
    only = set(args.only.split(","))

    freeze = check_freeze(args.split)
    params = kgconfig.frozen_params()
    data = load_split(args.split, allow_eval=(args.split == "eval"))
    if args.posthoc_markup:
        import posthoc_assistant_markup as PH
        res = PH.run(Path(args.posthoc_markup).resolve(), data)
        print(json.dumps({k: {"as_scored": v["as_scored"], "without_markup": v["without_step_numbers_and_citation_ids"]}
                          for k, v in res.items()}, ensure_ascii=False, indent=1))
        return 0
    if args.cloud_comparison:
        import exp_cloud_comparison as CC
        local = Path(args.cloud_comparison).resolve()
        run = Run(base=local.parent, run_id=local.name, split=args.split)
        run.log(f"supplementary cloud model comparison on {args.split} ({args.cloud_model}); local results unchanged")
        write_json(run.dir / "cloud_model_comparison_freeze_check.json", freeze)
        res = CC.run(run, data, Models(run=None, seed=params.get("seed", 0)), params, local, model=args.cloud_model)
        run.log(f"cloud comparison done: calls={res['cloud']['calls']} cost_usd={res['cloud']['total_cost_usd']} "
                f"models={res['cloud']['model_ids_reported']}")
        return 0
    base = KG_ROOT / "results" if args.split == "eval" else KG_ROOT / "results" / "dev_runs"
    run = Run(base=base, run_id=args.run_id, split=args.split)
    run.log(f"run {run.run_id} split={args.split} cases={len(data['cases'])} queries={len(data['queries'])} "
            f"tasks={len(data['assistant_tasks'])} media={len(data['media_scripts'])} errors={len(data['injected_errors'])}")
    write_json(run.dir / "freeze_check.json", freeze)
    shutil.copy(kgconfig.FROZEN_FILE, run.dir / "frozen_params.json")
    shutil.copy(KG_ROOT / "app" / "kg" / "prompts.py", run.dir / "prompts.py")
    shutil.copy(kgconfig.SETTINGS_FILE, run.dir / "kg_settings.json")
    if args.split == "eval":
        for f in ("FROZEN", "MANIFEST_SHA256.txt"):
            p = KG_ROOT / "datasets" / "eval" / f
            if p.exists():
                shutil.copy(p, run.dir / f"eval_{f}")
    models = Models(run=run, seed=params.get("seed", 0))
    status, results, metrics = {}, {}, {}

    def step(key, name, fn):
        if key not in only:
            status[name] = "skipped"
            return None
        t0 = time.perf_counter()
        run.log(f"--- {name} start")
        try:
            r = fn()
            status[name] = {"status": "ok", "seconds": round(time.perf_counter() - t0, 1)}
            results[name] = r
            if isinstance(r, dict) and "metrics" in r:
                metrics[name] = r["metrics"]
            return r
        except Exception as e:  # noqa: BLE001  keep going, record the failure
            status[name] = {"status": "failed", "error": repr(e), "traceback": traceback.format_exc(),
                            "seconds": round(time.perf_counter() - t0, 1)}
            run.log(f"!!! {name} failed: {e!r}")
            return None

    import exp_a_structuring as A
    import exp_b_retrieval as B
    import exp_c_media as C
    import exp_d_workflow as D
    import exp_e_assistant as E
    import exp_f_comparison as F

    if args.reuse_a:
        if args.split == "eval":
            raise SystemExit("--reuse-a is a development option and is not allowed for the eval split")
        import scoring as S
        outs = {}
        for line in open(Path(args.reuse_a) / "A_structuring" / "outputs.jsonl", encoding="utf-8"):
            r = json.loads(line)
            outs[r.pop("case_id")] = r
        cmap = {c["case_id"]: c for c in data["cases"]}
        scores = [S.score_structuring(cmap[k], v["output"]) for k, v in outs.items()]
        a = {"outputs": outs, "scores": scores, "metrics": S.aggregate_structuring(scores) | {"reused_from": args.reuse_a}}
        status["A_structuring"] = f"reused from {args.reuse_a}"
        metrics["A_structuring"] = a["metrics"]
    else:
        a = step("A", "A_structuring", lambda: A.run_structuring(run, data, models, params))
    step("R", "A_review_support", lambda: A.run_review_support(run, data, models, params))
    b = step("B", "B_retrieval", lambda: B.run(run, data, models, params))
    e = step("E", "E_assistant", lambda: E.run(run, data, models, params, a)) if a else None
    if a and b and e:
        step("F", "F_comparison", lambda: F.run(run, data, models, params, a, b, e))
    else:
        status["F_comparison"] = "skipped (needs A, B, E)"
    c = step("C", "C_media", lambda: C.run(run, data, models, params))
    if a:
        step("D", "D_workflow", lambda: D.run(run, data, models, params, a, c, e))
    else:
        status["D_workflow"] = "skipped (needs A)"

    # representative materials of the first video (clean variant) -> <run>/representative_materials/
    if c:
        rep = run.sub("representative_materials")
        vids = sorted(k for k, v in c["results"].items() if v["kind"] == "video" and k.endswith("-clean"))
        auds = sorted(k for k, v in c["results"].items() if v["kind"] == "audio" and k.endswith("-clean"))
        for key in vids[:1] + auds[:1]:
            r = c["results"][key]
            for src in [r["documents"]["md"], r["documents"]["docx"], r["documents"]["checklist"], r.get("pptx"),
                        r.get("slide_previews_pdf")] + [m.get("slide") for m in r["materials"]] + \
                       [m.get("clip") for m in r["materials"][:2]] + [m.get("keyframe") for m in r["materials"]]:
                if src and Path(src).exists():
                    shutil.copy(src, rep / f"{key}_{Path(src).name}")
        (rep / "README.md").write_text(
            "Representative generated materials (copies). SYNTHETIC: TTS speech (macOS voice Lesya) and rendered "
            "schematic slides, not recordings of people or workplaces. Drafts prepared with a local model; "
            "approved in Experiment D only by a simulated reviewer role.\n", encoding="utf-8")
    # slide previews -> screenshots/ (first video, clean variant)
    if c and args.split == "eval":
        shots = KG_ROOT / "screenshots"
        shots.mkdir(exist_ok=True)
        vids = [k for k, v in c["results"].items() if v["kind"] == "video" and k.endswith("-clean")]
        if vids:
            mats = c["results"][vids[0]]["materials"]
            for i, mm in enumerate(mats[:3], 1):
                if mm.get("slide"):
                    shutil.copy(mm["slide"], shots / f"media_slide_preview_{i}.png")

    env = environment_info(models)
    env["whisper_medium_sha256"] = common.whisper_checkpoint_sha256()
    env["total_runtime_seconds"] = round(run.elapsed(), 1)
    write_json(run.dir / "environment.json", env)
    summary = {"run_id": run.run_id, "split": args.split, "finished_utc": datetime.now(timezone.utc).isoformat(),
               "status": status, "metrics": metrics, "total_runtime_seconds": round(run.elapsed(), 1),
               "llm_calls": models._llm.calls if models._llm else 0}
    write_json(run.dir / "metrics_all.json", summary)
    import report
    md = report.render(summary, env, run.dir)
    (run.dir / "REPORT.md").write_text(md, encoding="utf-8")
    if args.split == "eval":
        (KG_ROOT / "results" / "LATEST.md").write_text(md, encoding="utf-8")
    run.log(f"finished in {run.elapsed():.0f}s; status: " + json.dumps({k: (v if isinstance(v, str) else v['status']) for k, v in status.items()}))
    return 0 if all((isinstance(v, str) or v["status"] == "ok") for v in status.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
