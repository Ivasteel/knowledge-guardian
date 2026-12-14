"""Integration test of fixture rendering and the frame/clip steps (no ASR or LLM)."""
import shutil

import pytest

from kg import media

pytestmark = pytest.mark.skipif(shutil.which("say") is None or not shutil.os.path.exists(media.FFMPEG),
                                reason="macOS say and ffmpeg required")

SCRIPT = {"media_id": "TEST-V", "kind": "video", "case_id": "X", "stages": [
    {"stage_id": 1, "title": "Підготовка", "narration": "Вимкніть живлення. Перевірте замок.", "visual": "Вимикач і замок"},
    {"stage_id": 2, "title": "Заміна", "narration": "Зніміть кришку. Замініть фільтр.", "visual": "Кришка і фільтр"}]}


def test_render_and_frames(tmp_path):
    fx = media.render_fixture(SCRIPT, tmp_path / "fx")
    assert len(fx["stage_intervals"]) == 2 and fx["stage_intervals"][1][0] > fx["stage_intervals"][0][1]
    v = fx["files"]["video_clean"]
    assert media.duration(v) > 2
    scenes = media.scene_changes(v, 0.01)
    assert any(abs(s - fx["slide_change_times"][1]) < 0.25 for s in scenes)
    t = (fx["stage_intervals"][1][0] + fx["stage_intervals"][1][1]) / 2
    kf = media.extract_frame(v, t, tmp_path / "kf.png")
    assert media.nearest_reference_slide(kf, fx["reference_slides"])[0] == 2
    clip = media.extract_clip(v, *fx["stage_intervals"][0], tmp_path / "c.mp4")
    assert media.duration(clip) > 0.5
