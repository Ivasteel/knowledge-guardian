"""Media fixtures and the audio/video pipeline.

Fixtures are SYNTHETIC: speech is macOS TTS (voice "Lesya"), frames are schematic
slides rendered with Pillow. They are not recordings of people or workplaces.

Pipeline on an MP4/WAV: whisper transcription with timestamps -> stage
identification (LLM segmentation of the timestamped transcript; pause-based
segmentation is computed for comparison) -> key frames (ffmpeg scene detection
plus one representative frame per identified stage) -> one clip per stage ->
illustrated slides (PPTX + PNG previews) -> instruction (Markdown, DOCX) and checklist.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import textwrap
import time
import wave
from pathlib import Path

import numpy as np

from . import config, prompts
from .llm import extract_json

FFMPEG = shutil.which("ffmpeg") or "/opt/homebrew/bin/ffmpeg"
FFPROBE = shutil.which("ffprobe") or "/opt/homebrew/bin/ffprobe"
FONT = "/System/Library/Fonts/Supplemental/Arial Unicode.ttf"
FONT_BOLD = "/System/Library/Fonts/Supplemental/Arial Bold.ttf"
W, H = 1280, 720
SYNTH_LABEL = "Синтетичний матеріал: мовлення синтезовано (TTS, голос Lesya), кадр - схематичний слайд"


def _run(cmd, **kw):
    return subprocess.run(cmd, check=True, capture_output=True, text=True, **kw)


def sha256(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def duration(path) -> float:
    r = _run([FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(r.stdout.strip())


# ------------------------------------------------------------------ WAV helpers
def read_wav(path):
    with wave.open(str(path), "rb") as w:
        sr = w.getframerate()
        n = w.getnframes()
        ch = w.getnchannels()
        data = np.frombuffer(w.readframes(n), dtype=np.int16).astype(np.float32) / 32768.0
    if ch > 1:
        data = data.reshape(-1, ch).mean(axis=1)
    return data, sr


def write_wav(path, data, sr):
    x = np.clip(data, -1.0, 1.0)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((x * 32767.0).astype(np.int16).tobytes())


def speech_bounds(x, sr, thr_db=-40.0, win=0.02):
    """First and last sample index whose short-time RMS exceeds thr_db (dBFS)."""
    n = max(1, int(sr * win))
    frames = len(x) // n
    if frames == 0:
        return 0, len(x)
    rms = np.sqrt(np.mean(x[: frames * n].reshape(frames, n) ** 2, axis=1) + 1e-12)
    db = 20 * np.log10(rms + 1e-12)
    idx = np.where(db > thr_db)[0]
    if len(idx) == 0:
        return 0, len(x)
    return int(idx[0] * n), int(min(len(x), (idx[-1] + 1) * n))


# ------------------------------------------------------------------ slides
def _font(size, bold=False):
    from PIL import ImageFont
    try:
        return ImageFont.truetype(FONT_BOLD if bold else FONT, size)
    except OSError:
        return ImageFont.truetype(FONT, size)


def _wrap(draw, text, font, width_px):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= width_px:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def render_slide(path, stage_no, n_stages, title, visual, media_id):
    """Plain schematic slide: white background, black text and simple shapes, grey fills."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, W - 20, H - 20], outline="black", width=3)
    d.text((50, 40), f"Етап {stage_no} з {n_stages}", fill="black", font=_font(28))
    d.text((W - 300, 40), media_id, fill="black", font=_font(24))
    y = 90
    for line in _wrap(d, title, _font(44, True), W - 120)[:2]:
        d.text((50, y), line, fill="black", font=_font(44, True))
        y += 56
    # numbered circle, arrow and a grey box with the visual description
    cx, cy = 120, y + 150
    d.ellipse([cx - 60, cy - 60, cx + 60, cy + 60], outline="black", width=4, fill=(230, 230, 230))
    d.text((cx, cy), str(stage_no), fill="black", font=_font(64, True), anchor="mm")
    d.line([cx + 70, cy, cx + 150, cy], fill="black", width=5)
    d.polygon([(cx + 150, cy - 14), (cx + 175, cy), (cx + 150, cy + 14)], fill="black")
    bx0, by0, bx1 = cx + 190, y + 20, W - 50
    lines = _wrap(d, visual, _font(32), bx1 - bx0 - 40)[:8]
    by1 = max(by0 + 260, by0 + 40 + 44 * len(lines))
    d.rectangle([bx0, by0, bx1, by1], outline="black", width=3, fill=(240, 240, 240))
    ty = by0 + 20
    for line in lines:
        d.text((bx0 + 20, ty), line, fill="black", font=_font(32))
        ty += 44
    # progress marks
    for i in range(n_stages):
        x0 = 50 + i * 60
        d.rectangle([x0, H - 90, x0 + 44, H - 70], outline="black", width=2,
                    fill="black" if i + 1 == stage_no else "white")
    d.text((50, H - 60), SYNTH_LABEL, fill="black", font=_font(20))
    img.save(path)
    return path


# ------------------------------------------------------------------ fixtures
def render_fixture(script: dict, out_dir, voice="Lesya", lead_in=0.6, stage_pause=1.2, tail=0.8,
                   snr_db=10.0, seed=0) -> dict:
    """Render TTS speech per stage (recording stage start/end), slides and MP4, plus a noisy variant."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    stages = script["stages"]
    pieces, sr = [], None
    stage_log = []
    for st in stages:
        wav = out / f"tts_stage_{st['stage_id']}.wav"
        t0 = time.perf_counter()
        _run(["say", "-v", voice, "-o", str(wav), "--data-format=LEI16@22050", st["narration"]])
        x, sr = read_wav(wav)
        a, b = speech_bounds(x, sr)
        pieces.append(x[a:b])
        stage_log.append({"stage_id": st["stage_id"], "tts_seconds": round(time.perf_counter() - t0, 3)})
    timeline = [np.zeros(int(lead_in * sr), dtype=np.float32)]
    t = lead_in
    intervals = []
    for i, p in enumerate(pieces):
        start = t
        timeline.append(p)
        t += len(p) / sr
        intervals.append([round(start, 3), round(t, 3)])
        gap = stage_pause if i < len(pieces) - 1 else tail
        timeline.append(np.zeros(int(gap * sr), dtype=np.float32))
        t += gap
    clean = np.concatenate(timeline)
    clean_wav = out / "audio_clean.wav"
    write_wav(clean_wav, clean, sr)
    # additive white Gaussian noise at the given SNR relative to the active speech power
    speech = np.concatenate(pieces)
    p_s = float(np.mean(speech ** 2))
    p_n = p_s / (10 ** (snr_db / 10))
    rng = np.random.default_rng(seed)
    noisy = clean + rng.normal(0.0, np.sqrt(p_n), size=clean.shape).astype(np.float32)
    noisy_wav = out / "audio_noisy.wav"
    write_wav(noisy_wav, noisy, sr)
    manifest = {
        "media_id": script["media_id"], "kind": script["kind"], "case_id": script.get("case_id"),
        "synthetic": True, "voice": voice, "sample_rate": sr,
        "lead_in_s": lead_in, "stage_pause_s": stage_pause, "tail_s": tail, "noise": {"type": "white_gaussian",
                                                                                     "snr_db": snr_db, "seed": seed},
        "stage_intervals": intervals, "duration_s": round(len(clean) / sr, 3),
        "files": {"audio_clean": str(clean_wav), "audio_noisy": str(noisy_wav)}, "tts": stage_log,
    }
    if script["kind"] == "video":
        slides = []
        for st in stages:
            pth = out / f"ref_slide_{st['stage_id']}.png"
            render_slide(pth, st["stage_id"], len(stages), st["title"], st.get("visual", ""), script["media_id"])
            slides.append(str(pth))
        # slide i is shown from the speech start of stage i (stage 1 from t=0) to the start of stage i+1
        changes = [0.0] + [iv[0] for iv in intervals[1:]]
        ends = changes[1:] + [manifest["duration_s"]]
        lst = out / "slides_concat.txt"
        with open(lst, "w", encoding="utf-8") as f:
            for pth, a, b in zip(slides, changes, ends):
                f.write(f"file '{pth}'\nduration {b - a:.3f}\n")
            f.write(f"file '{slides[-1]}'\n")
        for variant, wavp in (("clean", clean_wav), ("noisy", noisy_wav)):
            mp4 = out / f"video_{variant}.mp4"
            _run([FFMPEG, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-i", str(wavp),
                  "-vf", "fps=25,format=yuv420p", "-c:v", "libx264", "-preset", "veryfast", "-tune", "stillimage",
                  "-c:a", "aac", "-b:a", "128k", "-shortest", str(mp4)])
            manifest["files"][f"video_{variant}"] = str(mp4)
        manifest["slide_change_times"] = [round(x, 3) for x in changes]
        manifest["reference_slides"] = slides
    manifest["sha256"] = {k: sha256(v) for k, v in manifest["files"].items()}
    with open(out / "fixture_manifest.json", "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=1)
    return manifest


# ------------------------------------------------------------------ ASR
class Transcriber:
    def __init__(self, model_name="medium", device=None):
        import torch
        import whisper
        self.device = device or ("mps" if torch.backends.mps.is_available() else "cpu")
        t0 = time.perf_counter()
        root = str(config.WHISPER_DIR)  # checkpoint directory (KG_WHISPER_DIR, default ~/.cache/whisper)
        try:
            self.model = whisper.load_model(model_name, device=self.device, download_root=root)
        except Exception:  # fall back to CPU if MPS is not usable
            self.device = "cpu"
            self.model = whisper.load_model(model_name, device="cpu", download_root=root)
        self.load_seconds = time.perf_counter() - t0
        self.model_name = model_name
        self.whisper_version = getattr(whisper, "__version__", "unknown")

    def info(self):
        return {"model": f"openai-whisper {self.model_name}", "version": self.whisper_version, "device": self.device,
                "language": "uk", "temperature": 0.0, "condition_on_previous_text": False}

    def transcribe(self, path) -> dict:
        t0 = time.perf_counter()
        r = self.model.transcribe(str(path), language="uk", temperature=0.0, fp16=(self.device != "cpu"),
                                  condition_on_previous_text=False, verbose=None)
        secs = time.perf_counter() - t0
        segs = [{"id": i, "start": round(float(s["start"]), 3), "end": round(float(s["end"]), 3),
                 "text": s["text"].strip()} for i, s in enumerate(r["segments"])]
        return {"text": " ".join(s["text"] for s in segs), "segments": segs, "seconds": round(secs, 3)}


# ------------------------------------------------------------------ stages
def segment_stages_llm(llm, transcript: dict, max_tokens=900, meta=None, show_pauses=False) -> dict:
    segs = transcript["segments"]
    if show_pauses:
        lines = "\n".join(f"[{s['id']}] {s['start']:.1f}-{s['end']:.1f} (пауза перед фрагментом "
                          f"{max(0.0, s['start'] - (segs[i - 1]['end'] if i else 0.0)):.1f} с): {s['text']}"
                          for i, s in enumerate(segs))
        template = prompts.MEDIA_SEG_USER_PAUSES
    else:
        lines = "\n".join(f"[{s['id']}] {s['start']:.1f}-{s['end']:.1f}: {s['text']}" for s in segs)
        template = prompts.MEDIA_SEG_USER
    resp = llm.chat(prompts.MEDIA_SEG_SYSTEM, template.format(segments=lines),
                    max_tokens=max_tokens, purpose="media_segmentation", meta=meta)
    obj, status = extract_json(resp["response"])
    raw = obj.get("stages", []) if isinstance(obj, dict) else (obj if isinstance(obj, list) else [])
    stages = []
    for st in raw:
        if not isinstance(st, dict):
            continue
        try:
            a, b = int(st.get("first_segment")), int(st.get("last_segment"))
        except (TypeError, ValueError):
            continue
        a, b = max(0, min(a, len(segs) - 1)), max(0, min(b, len(segs) - 1))
        if b < a:
            a, b = b, a
        cl = st.get("checklist") or []
        stages.append({"title": str(st.get("title", "")).strip(), "first": a, "last": b,
                       "step": str(st.get("step", "")).strip(),
                       "checklist": [str(x).strip() for x in cl if str(x).strip()] if isinstance(cl, list) else []})
    stages.sort(key=lambda s: s["first"])
    # make ranges contiguous and non-overlapping (each transcript segment belongs to one stage)
    clean = []
    for s in stages:
        if clean and s["first"] <= clean[-1]["last"]:
            s["first"] = clean[-1]["last"] + 1
        if s["first"] > s["last"]:
            continue
        clean.append(s)
    if clean:
        clean[0]["first"] = 0
        for prev, nxt in zip(clean, clean[1:]):
            prev["last"] = nxt["first"] - 1
        clean[-1]["last"] = len(segs) - 1
    elif segs:
        clean = [{"title": "Етап 1", "first": 0, "last": len(segs) - 1,
                  "step": " ".join(x["text"] for x in segs), "checklist": []}]
    for i, s in enumerate(clean, 1):
        s["stage_no"] = i
        s["start"] = segs[s["first"]]["start"]
        s["end"] = segs[s["last"]]["end"]
        s["transcript"] = " ".join(x["text"] for x in segs[s["first"]: s["last"] + 1])
    return {"method": "llm_segmentation", "stages": clean, "parse_status": status, "seconds": resp["seconds"],
            "raw": resp["response"]}


def silence_intervals(audio_path, noise_db=-35, min_dur=0.9):
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", str(audio_path), "-af",
                        f"silencedetect=noise={noise_db}dB:d={min_dur}", "-f", "null", "-"],
                       capture_output=True, text=True)
    starts = [float(x) for x in re.findall(r"silence_start: ([0-9.]+)", r.stderr)]
    ends = [float(x) for x in re.findall(r"silence_end: ([0-9.]+)", r.stderr)]
    return list(zip(starts, ends + [None] * (len(starts) - len(ends))))


def segment_stages_pause(audio_path, transcript, noise_db=-35, min_dur=0.9) -> dict:
    """Comparison method: boundaries at long silences of the signal (ffmpeg silencedetect)."""
    total = duration(audio_path)
    sil = [(a, b if b is not None else total) for a, b in silence_intervals(audio_path, noise_db, min_dur)]
    inner = [(a + b) / 2 for a, b in sil if a > 0.05 and b < total - 0.05]
    bounds = [0.0] + inner + [total]
    stages = []
    for i in range(len(bounds) - 1):
        a, b = bounds[i], bounds[i + 1]
        segs = [s for s in transcript["segments"] if a <= (s["start"] + s["end"]) / 2 < b]
        if not segs:
            continue
        stages.append({"stage_no": len(stages) + 1, "start": segs[0]["start"], "end": segs[-1]["end"],
                       "transcript": " ".join(s["text"] for s in segs), "step": " ".join(s["text"] for s in segs),
                       "checklist": [], "title": f"Етап {len(stages) + 1}"})
    return {"method": "pause_based", "stages": stages, "silences": sil}


# ------------------------------------------------------------------ video
def scene_changes(video, threshold=0.3) -> list[float]:
    r = subprocess.run([FFMPEG, "-hide_banner", "-i", str(video), "-vf",
                        f"select='gt(scene,{threshold})',showinfo", "-vsync", "vfr", "-f", "null", "-"],
                       capture_output=True, text=True)
    return [round(float(x), 3) for x in re.findall(r"pts_time:([0-9.]+)", r.stderr)]


def extract_frame(video, t, path):
    _run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1", str(path)])
    return str(path)


def extract_clip(video, a, b, path):
    _run([FFMPEG, "-y", "-loglevel", "error", "-ss", f"{max(0.0, a):.3f}", "-to", f"{b:.3f}", "-i", str(video),
          "-c:v", "libx264", "-preset", "veryfast", "-c:a", "aac", "-b:a", "96k", str(path)])
    return str(path)


def nearest_reference_slide(frame_path, ref_slides) -> tuple[int, float]:
    from PIL import Image
    f = np.asarray(Image.open(frame_path).convert("L").resize((320, 180)), dtype=np.float32)
    best, bd = -1, 1e9
    for i, rp in enumerate(ref_slides, 1):
        r = np.asarray(Image.open(rp).convert("L").resize((320, 180)), dtype=np.float32)
        dist = float(np.mean(np.abs(f - r)))
        if dist < bd:
            best, bd = i, dist
    return best, bd


# ------------------------------------------------------------------ materials
def slide_preview(path, stage, n, media_id, keyframe=None):
    """PNG preview composed with Pillow from the same content as the PPTX slide (not a PowerPoint render)."""
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    d.rectangle([10, 10, W - 10, H - 10], outline="black", width=2)
    d.text((40, 30), f"Крок {stage['stage_no']} з {n}: {stage['title']}"[:70], fill="black", font=_font(34, True))
    x_text = 40
    if keyframe:
        kf = Image.open(keyframe).convert("RGB").resize((560, 315))
        img.paste(kf, (40, 100))
        d.rectangle([40, 100, 600, 415], outline="black", width=2)
        x_text = 630
    y = 100
    for line in _wrap(d, stage.get("step", ""), _font(26), W - x_text - 40)[:9]:
        d.text((x_text, y), line, fill="black", font=_font(26))
        y += 34
    y = max(y + 20, 440)
    d.text((40, y), "Контрольний перелік:", fill="black", font=_font(26, True))
    y += 38
    for item in stage.get("checklist", [])[:4]:
        d.rectangle([44, y + 6, 64, y + 26], outline="black", width=2)
        d.text((76, y), item[:95], fill="black", font=_font(24))
        y += 34
    d.text((40, H - 44), "Проєкт підготовлено із застосуванням ШІ, потребує перевірки. " + SYNTH_LABEL[:60],
           fill="black", font=_font(16))
    img.save(path)
    return str(path)


def build_pptx(path, media_id, stages, keyframes):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    prs = Presentation()
    prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
    blank = prs.slide_layouts[6]
    s = prs.slides.add_slide(blank)
    tb = s.shapes.add_textbox(Inches(0.6), Inches(2.5), Inches(12), Inches(2.5)).text_frame
    tb.text = f"Навчальні слайди: {media_id}"
    tb.paragraphs[0].runs[0].font.size = Pt(36)
    p = tb.add_paragraph()
    p.text = "Проєкт підготовлено із застосуванням штучного інтелекту; потребує перевірки фахівцем. " + SYNTH_LABEL
    p.runs[0].font.size = Pt(16)
    for st, kf in zip(stages, keyframes):
        s = prs.slides.add_slide(blank)
        t = s.shapes.add_textbox(Inches(0.5), Inches(0.3), Inches(12.3), Inches(0.9)).text_frame
        t.text = f"Крок {st['stage_no']}: {st['title']}"
        t.paragraphs[0].runs[0].font.size = Pt(28)
        left = Inches(0.5)
        if kf:
            s.shapes.add_picture(kf, Inches(0.5), Inches(1.3), width=Inches(6.2))
            left = Inches(7.0)
        body = s.shapes.add_textbox(left, Inches(1.3), Inches(5.8 if kf else 12), Inches(3)).text_frame
        body.word_wrap = True
        body.text = st.get("step", "")
        body.paragraphs[0].runs[0].font.size = Pt(18)
        cl = s.shapes.add_textbox(Inches(0.5), Inches(5.0), Inches(12.3), Inches(2.2)).text_frame
        cl.word_wrap = True
        cl.text = "Контрольний перелік:"
        cl.paragraphs[0].runs[0].font.size = Pt(16)
        for item in st.get("checklist", []):
            pp = cl.add_paragraph()
            pp.text = "☐ " + item
            pp.runs[0].font.size = Pt(16)
    prs.save(path)
    return str(path)


def build_instruction(md_path, docx_path, checklist_path, media_id, source, stages, keyframes, method):
    lines = [f"# Інструкція (проєкт): {media_id}", "",
             "> Проєкт підготовлено із застосуванням штучного інтелекту з розшифровки пояснення. "
             "Потребує перевірки фахівцем з перевірки; до затвердження недоступний користувачам.", "",
             f"> {SYNTH_LABEL}.", "", f"Джерело: {source['path']} (SHA-256 {source['sha256'][:16]}...)",
             f"Метод визначення етапів: {method}", ""]
    for st, kf in zip(stages, keyframes):
        lines += [f"## Крок {st['stage_no']}. {st['title']}", f"Фрагмент: {st['start']:.1f}-{st['end']:.1f} с", ""]
        if kf:
            lines += [f"![Кадр кроку {st['stage_no']}]({Path(kf).name})", ""]
        lines += [st.get("step", ""), ""]
    Path(md_path).write_text("\n".join(lines), encoding="utf-8")
    cl = [f"# Контрольний перелік (проєкт): {media_id}", ""]
    for st in stages:
        cl.append(f"## Крок {st['stage_no']}. {st['title']}")
        cl += [f"- [ ] {x}" for x in st.get("checklist", [])]
        cl.append("")
    Path(checklist_path).write_text("\n".join(cl), encoding="utf-8")
    from docx import Document
    from docx.shared import Inches
    doc = Document()
    doc.add_heading(f"Інструкція (проєкт): {media_id}", level=1)
    doc.add_paragraph("Проєкт підготовлено із застосуванням штучного інтелекту з розшифровки пояснення. "
                      "Потребує перевірки фахівцем з перевірки. " + SYNTH_LABEL + ".")
    for st, kf in zip(stages, keyframes):
        doc.add_heading(f"Крок {st['stage_no']}. {st['title']}", level=2)
        if kf:
            doc.add_picture(kf, width=Inches(4.5))
        doc.add_paragraph(st.get("step", ""))
        for x in st.get("checklist", []):
            doc.add_paragraph("☐ " + x)
    doc.save(docx_path)
    return {"md": str(md_path), "docx": str(docx_path), "checklist": str(checklist_path)}


def process_media(llm, transcriber, media_path, kind, media_id, out_dir, scene_threshold=0.3,
                  pause_noise_db=-35, pause_min_dur=0.9, seg_max_tokens=900, audio_path=None,
                  seg_show_pauses=False) -> dict:
    """Run the full pipeline on one MP4 (video) or WAV (audio). Returns stages, key frames, materials."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    timing = {}
    t0 = time.perf_counter()
    tr = transcriber.transcribe(media_path)
    timing["transcription_s"] = tr["seconds"]
    (out / "transcript.json").write_text(json.dumps(tr, ensure_ascii=False, indent=1), encoding="utf-8")
    seg = segment_stages_llm(llm, tr, max_tokens=seg_max_tokens, meta={"media_id": media_id},
                             show_pauses=seg_show_pauses)
    timing["segmentation_llm_s"] = seg["seconds"]
    pause = segment_stages_pause(audio_path or media_path, tr, pause_noise_db, pause_min_dur)
    stages = seg["stages"]
    keyframes, clips, scenes, kf_times = [], [], [], []
    if kind == "video":
        t1 = time.perf_counter()
        scenes = scene_changes(media_path, scene_threshold)
        for st in stages:
            inside = [t for t in scenes if st["start"] <= t < st["end"]]
            t = (inside[0] + 0.5) if inside and inside[0] + 0.5 < st["end"] else (st["start"] + st["end"]) / 2
            kf_times.append(round(t, 3))
            keyframes.append(extract_frame(media_path, t, out / f"keyframe_{st['stage_no']}.png"))
            clips.append(extract_clip(media_path, st["start"] - 0.2, st["end"] + 0.2, out / f"clip_{st['stage_no']}.mp4"))
        timing["frames_clips_s"] = round(time.perf_counter() - t1, 3)
    else:
        keyframes = [None] * len(stages)
        clips = [None] * len(stages)
    t2 = time.perf_counter()
    previews = [slide_preview(out / f"slide_preview_{st['stage_no']}.png", st, len(stages), media_id, kf)
                for st, kf in zip(stages, keyframes)] if kind == "video" else [None] * len(stages)
    pptx = build_pptx(str(out / "slides.pptx"), media_id, stages, keyframes) if kind == "video" else None
    previews_pdf = None
    if kind == "video" and previews:
        from PIL import Image
        imgs = [Image.open(p).convert("RGB") for p in previews]
        previews_pdf = str(out / "slide_previews.pdf")
        imgs[0].save(previews_pdf, save_all=True, append_images=imgs[1:])
    src = {"path": Path(media_path).name, "sha256": sha256(media_path)}
    docs = build_instruction(out / "instruction.md", out / "instruction.docx", out / "checklist.md", media_id, src,
                             stages, keyframes, seg["method"])
    timing["materials_s"] = round(time.perf_counter() - t2, 3)
    timing["total_s"] = round(time.perf_counter() - t0, 3)
    materials = []
    for st, kf, cp, pv in zip(stages, keyframes, clips, previews):
        materials.append({"start": st["start"], "end": st["end"], "clip": cp, "slide": pv, "keyframe": kf,
                          "instruction": st.get("step", ""), "checklist": st.get("checklist", []),
                          "title": st.get("title", "")})
    result = {"media_id": media_id, "kind": kind, "transcript": tr, "segmentation": {k: v for k, v in seg.items()},
              "pause_segmentation": pause, "scene_changes": scenes, "keyframe_times": kf_times,
              "materials": materials, "pptx": pptx, "slide_previews_pdf": previews_pdf, "documents": docs,
              "timing": timing}
    (out / "pipeline_result.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    return result
