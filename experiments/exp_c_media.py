"""Experiment C: audio and video pipeline on locally rendered SYNTHETIC fixtures
(macOS TTS voice "Lesya" and Pillow schematic slides; no recordings of people)."""
from __future__ import annotations

import json
from pathlib import Path

import scoring as S
from common import write_csv, write_json
from kg import media


def _boundary_eval(ref_ivs, pred_stages, tol=1.5):
    ref_b = [iv[0] for iv in ref_ivs[1:]]
    pred_b = [s["start"] for s in pred_stages[1:]]
    used, tp = set(), 0
    for b in pred_b:
        j = next((i for i, r in enumerate(ref_b) if i not in used and abs(r - b) <= tol), None)
        if j is not None:
            used.add(j)
            tp += 1
    p = tp / len(pred_b) if pred_b else (1.0 if not ref_b else 0.0)
    r = tp / len(ref_b) if ref_b else 1.0
    return {"ref_boundaries": len(ref_b), "pred_boundaries": len(pred_b), "matched": tp, "precision": p, "recall": r,
            "stage_count_correct": len(pred_stages) == len(ref_ivs), "tolerance_s": tol}


def _scene_eval(ref_changes, scenes, tol=0.25):
    ref = ref_changes[1:]
    hit = sum(1 for r in ref if any(abs(s - r) <= tol for s in scenes))
    prec = sum(1 for s in scenes if any(abs(s - r) <= tol for r in ref))
    return {"ref_changes": len(ref), "detected": len(scenes), "recall": hit / len(ref) if ref else None,
            "precision": prec / len(scenes) if scenes else None}


def _artifact_check(res):
    """Existence and validity of the generated files (opened again with independent readers)."""
    from docx import Document
    from pptx import Presentation
    ok = {}
    d = res["documents"]
    ok["instruction_md"] = Path(d["md"]).exists() and Path(d["md"]).stat().st_size > 0
    ok["checklist_md"] = Path(d["checklist"]).exists() and "- [ ]" in Path(d["checklist"]).read_text(encoding="utf-8")
    try:
        ok["instruction_docx"] = len(Document(d["docx"]).paragraphs) > 2
    except Exception:  # noqa: BLE001
        ok["instruction_docx"] = False
    if res["kind"] == "video":
        try:
            ok["slides_pptx"] = len(Presentation(res["pptx"]).slides) == len(res["materials"]) + 1
        except Exception:  # noqa: BLE001
            ok["slides_pptx"] = False
        ok["clips"] = all(m["clip"] and media.duration(m["clip"]) > 0.5 for m in res["materials"])
        ok["keyframes"] = all(m["keyframe"] and Path(m["keyframe"]).exists() for m in res["materials"])
        ok["slide_previews"] = all(m["slide"] and Path(m["slide"]).exists() for m in res["materials"])
    return ok


def run(run, data, models, params) -> dict:
    out = run.sub("C_media")
    mp = params["media"]
    scores, rows, results = [], [], {}
    for script in data["media_scripts"]:
        mid = script["media_id"]
        fx = media.render_fixture(script, out / mid / "fixture", stage_pause=mp["stage_pause_s"],
                                  snr_db=mp["snr_db"], seed=mp["noise_seed"])
        run.log(f"C fixture {mid}: {fx['duration_s']}s, stages={fx['stage_intervals']}")
        for variant in ("clean", "noisy"):
            wav = fx["files"][f"audio_{variant}"]
            src = fx["files"].get(f"video_{variant}", wav)
            res = media.process_media(models.llm, models.asr, src, script["kind"], f"{mid}-{variant}",
                                      out / mid / variant, scene_threshold=mp["scene_threshold"],
                                      pause_noise_db=mp["pause_noise_db"], pause_min_dur=mp["pause_min_dur"],
                                      seg_max_tokens=mp["seg_max_tokens"], audio_path=wav,
                                      seg_show_pauses=mp.get("seg_show_pauses", False))
            sc = S.score_media(script, fx["stage_intervals"], res["keyframe_times"], res["materials"],
                               transcript=res["transcript"]["text"])
            sc["variant"] = variant
            # pause-based segmentation scored on the same rules (instruction = transcript text of the stage)
            pmat = [{"start": s["start"], "end": s["end"], "clip": "n/a", "slide": "n/a",
                     "instruction": s["transcript"], "checklist": ["n/a"]} for s in res["pause_segmentation"]["stages"]]
            psc = S.score_media(script, fx["stage_intervals"], res["keyframe_times"], pmat)
            extra = {"boundaries_llm": _boundary_eval(fx["stage_intervals"], res["segmentation"]["stages"]),
                     "boundaries_pause": _boundary_eval(fx["stage_intervals"], res["pause_segmentation"]["stages"]),
                     "pause_stage_coverage": psc["stage_coverage"], "artifacts": _artifact_check(res),
                     "segmentation_parse_status": res["segmentation"]["parse_status"], "timing": res["timing"],
                     "audio_duration_s": fx["duration_s"],
                     "realtime_factor_asr": res["timing"]["transcription_s"] / fx["duration_s"]}
            if script["kind"] == "video":
                extra["scene_detection"] = _scene_eval(fx["slide_change_times"], res["scene_changes"])
                ident = []
                for i, m in enumerate(res["materials"]):
                    mid_t = (m["start"] + m["end"]) / 2
                    ref_stage = max(range(len(fx["stage_intervals"])),
                                    key=lambda j: max(0.0, min(fx["stage_intervals"][j][1], m["end"]) -
                                                      max(fx["stage_intervals"][j][0], m["start"]))) + 1
                    near, dist = media.nearest_reference_slide(m["keyframe"], fx["reference_slides"])
                    ident.append({"pred_stage": i + 1, "ref_stage": ref_stage, "nearest_slide": near,
                                  "mean_abs_diff": round(dist, 2), "correct": near == ref_stage, "t_mid": mid_t})
                extra["keyframe_slide_identity"] = ident
                extra["keyframe_slide_identity_rate"] = sum(x["correct"] for x in ident) / len(ident) if ident else None
            sc["extra"] = extra
            scores.append(sc)
            results[f"{mid}-{variant}"] = res
            rows.append({"media_id": mid, "variant": variant, "kind": script["kind"], "wer": sc["wer"]["wer"],
                         "stage_coverage": sc["stage_coverage"], "keyframe_correctness": sc["keyframe_correctness"],
                         "keyframe_precision": sc["keyframe_precision"],
                         "materials_completeness": sc["materials_completeness"],
                         "n_ref_stages": len(script["stages"]), "n_pred_stages": len(res["materials"]),
                         "boundary_recall_llm": extra["boundaries_llm"]["recall"],
                         "boundary_recall_pause": extra["boundaries_pause"]["recall"],
                         "pause_stage_coverage": psc["stage_coverage"],
                         "asr_seconds": res["timing"]["transcription_s"], "total_seconds": res["timing"]["total_s"],
                         "audio_seconds": fx["duration_s"], "artifacts_ok": all(extra["artifacts"].values())})
            run.log(f"C {mid}-{variant}: WER={sc['wer']['wer']:.3f} cov={sc['stage_coverage']} "
                    f"kf={sc['keyframe_correctness']} compl={sc['materials_completeness']} t={res['timing']['total_s']:.1f}s")
    metrics = {}
    for variant in ("clean", "noisy"):
        sub = [s for s in scores if s["variant"] == variant]
        metrics[variant] = S.aggregate_media(sub)
        metrics[variant]["pause_stage_coverage_mean"] = (sum(s["extra"]["pause_stage_coverage"] or 0 for s in sub) / len(sub)) if sub else None
        metrics[variant]["boundary_recall_llm_mean"] = (sum(s["extra"]["boundaries_llm"]["recall"] for s in sub) / len(sub)) if sub else None
        metrics[variant]["boundary_recall_pause_mean"] = (sum(s["extra"]["boundaries_pause"]["recall"] for s in sub) / len(sub)) if sub else None
        metrics[variant]["artifacts_all_ok_share"] = (sum(all(s["extra"]["artifacts"].values()) for s in sub) / len(sub)) if sub else None
        metrics[variant]["asr_realtime_factor_mean"] = (sum(s["extra"]["realtime_factor_asr"] for s in sub) / len(sub)) if sub else None
        vids = [s for s in sub if s["kind"] == "video"]
        metrics[variant]["keyframe_slide_identity_mean"] = (sum(s["extra"]["keyframe_slide_identity_rate"] or 0 for s in vids) / len(vids)) if vids else None
    write_json(out / "metrics.json", metrics)
    write_json(out / "scores.json", scores)
    write_csv(out / "per_media.csv", rows)
    return {"metrics": metrics, "results": results, "scores": scores}
