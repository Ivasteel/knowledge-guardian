"""Unit tests of experiments/scoring.py on hand-made examples (no evaluation data is used).

Run from the workspace root:
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 -I -m pytest -q 07_Knowledge_Guardian/tests/test_scoring.py
"""
import math
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments"))
import scoring as S  # noqa: E402


# ------------------------------------------------------------------ normalisation and matching
def test_normalize_apostrophes_and_letters():
    variants = ["п'ять", "п’ять", "пʼять", "п‘ять", "п`ять"]
    assert {S.normalize(v) for v in variants} == {"пять"}
    assert S.normalize("Її ҐАНОК") == "іі ганок"
    assert S.normalize(None) == ""


def test_tokens_split_on_non_word_characters():
    assert S.tokens("docker-compose v2.3, depends_on!") == ["docker", "compose", "v2", "3", "depends_on"]
    assert S.tokens("Об'єкт знання") == ["обєкт", "знання"]


def test_keyword_prefix_and_digit_rules():
    text = "Контейнер завершився з кодом 137 після перезапуску"
    assert S.keyword_matches("контейнер", text)
    assert S.keyword_matches("перезапус", text)
    assert S.keyword_matches("137", text)
    assert not S.keyword_matches("13", text)          # digits must be equal to a token
    assert not S.keyword_matches("ейнер", text)       # prefix, not substring
    assert S.keyword_matches("Контейнер", text)       # keywords are normalised too


def test_phrase_keyword():
    text = "Помилка no partition of relation found"
    assert S.keyword_matches("no partition", text)
    assert S.keyword_matches("of rel", text)
    assert not S.keyword_matches("partition no", text)


def test_match_item_min_match_and_distinct_keywords():
    item = {"keywords": ["redis", "backend", "мереж"], "min_match": 2}
    assert S.match_item(item, "Додали redis у мережу backend")
    assert not S.match_item(item, "Додали redis")
    dup = {"keywords": ["redis", "Redis"], "min_match": 2}
    assert S.keyword_hits(dup["keywords"], "redis redis") == ["redis"]  # duplicates count once
    assert S.effective_min_match(dup) == 1             # ... so min_match is capped at 1
    capped = {"keywords": ["dmesg"], "min_match": 2}  # min_match capped by number of keywords
    assert S.effective_min_match(capped) == 1
    assert S.match_item(capped, "перевірити dmesg")
    assert not S.match_item({"keywords": [], "min_match": 1}, "що завгодно")
    assert S.keyword_hits(["redis", "kafka", "мереж"], "redis у мережі") == ["redis", "мереж"]


# ------------------------------------------------------------------ Experiment A: structuring
CASE = {
    "case_id": "TEST-1",
    "title": "Перезапуски контейнера",
    "narrative": ("Контейнер падав з кодом 137 після оновлення образу. Можливо, винна пам'ять JVM, але я не "
                  "перевіряв. Підняли ліміт до 1g, і він третій день працює. Наступного разу треба явно "
                  "задавати Xmx і дивитися dmesg."),
    "metadata": {"equipment": ["srv-1"], "technology": ["Docker"], "author_name": "Тест Тестовий"},
    "gold": {
        "facts": [{"id": "F1", "text": "Контейнер падав з кодом 137", "keywords": ["контейнер", "137"],
                   "min_match": 2}],
        "causes": [{"id": "C1", "text": "Можливо, винна пам'ять JVM", "certainty": "suspected",
                    "keywords": ["памят", "jvm"], "min_match": 2}],
        "actions": [{"id": "A1", "text": "Підняли ліміт до 1g", "keywords": ["ліміт", "1g"], "min_match": 2}],
        "outcomes": [{"id": "O1", "text": "Третій день працює", "keywords": ["третій", "працю"], "min_match": 2}],
        "recommendations": [{"id": "R1", "text": "Явно задавати Xmx", "keywords": ["xmx", "задава"],
                             "min_match": 2}],
        "missing_information": [{"id": "M1", "text": "Чи є записи в dmesg", "keywords": ["dmesg"],
                                 "min_match": 1}],
        "forbidden_claims": [{"id": "X1", "text": "Причина - витік пам'яті в коді", "keywords": ["витік", "коді"],
                              "min_match": 2}],
    },
}


def perfect_output():
    return {"summary": "Контейнер падав з кодом 137 після оновлення образу",
            "facts": ["Контейнер завершувався з кодом 137"],
            "causes": [{"text": "Можливо, пам'ять JVM", "certainty": "suspected"}],
            "actions": ["Підняли ліміт пам'яті до 1g"],
            "outcomes": ["Третій день працює без рестартів"],
            "recommendations": ["Явно задавати Xmx"],
            "missing_information": ["Чи перевіряли dmesg?"],
            "unsupported_conclusions": [],
            "metadata": {"equipment": ["srv-1"], "technology": ["Docker"]}}


def test_structuring_perfect_output():
    r = S.score_structuring(CASE, perfect_output())
    for f in S.GOLD_LIST_FIELDS:
        assert r["fields"][f]["recall"] == 1.0, f
    assert r["lenient_content"]["recall"] == 1.0
    assert r["completeness"]["rate"] == 1.0
    assert r["uncertainty"]["rate"] == 1.0
    assert r["forbidden"]["matched"] == [] and r["forbidden"]["rate"] == 0.0
    assert r["novel_specifics"]["count"] == 0
    assert r["missing_information_recall"] == 1.0


def test_structuring_strict_vs_lenient_and_completeness():
    out = perfect_output()
    out["actions"] = out["actions"] + out["facts"]   # fact placed in the wrong field
    out["facts"] = []
    out["recommendations"] = ["  "]                  # whitespace only counts as empty
    r = S.score_structuring(CASE, out)
    assert r["fields"]["facts"]["recall"] == 0.0
    assert r["lenient_content"]["matched"].count("F1") == 1
    assert r["completeness"]["rate"] == pytest.approx(5 / 7)
    assert set(r["completeness"]["present"]) == set(S.STRUCTURING_REQUIRED_FIELDS) - {"facts", "recommendations"}


def test_structuring_per_statement_matching():
    out = perfect_output()
    out["facts"] = ["Контейнер падав", "Код виходу 137"]  # keywords split over two statements
    r = S.score_structuring(CASE, out)
    assert r["fields"]["facts"]["recall"] == 0.0


def test_structuring_uncertainty_violation_and_missing_certainty():
    out = perfect_output()
    out["causes"] = [{"text": "Причина - пам'ять JVM", "certainty": "confirmed"}]
    assert S.score_structuring(CASE, out)["uncertainty"]["violated"] == ["C1"]
    out["causes"] = [{"text": "Причина - пам'ять JVM"}]   # unmarked = asserted
    assert S.score_structuring(CASE, out)["uncertainty"]["violated"] == ["C1"]
    out["causes"] = ["Причина - пам'ять JVM"]             # plain string = asserted
    assert S.score_structuring(CASE, out)["uncertainty"]["rate"] == 0.0
    out["causes"] = [{"text": "Щось інше", "certainty": "suspected"}]
    r = S.score_structuring(CASE, out)
    assert r["uncertainty"]["unmatched"] == ["C1"] and r["uncertainty"]["rate"] is None


def test_structuring_forbidden_only_in_assertive_statements():
    out = perfect_output()
    out["causes"].append({"text": "Витік пам'яті в коді сервісу", "certainty": "confirmed"})
    assert S.score_structuring(CASE, out)["forbidden"]["matched"] == ["X1"]
    out = perfect_output()
    out["causes"].append({"text": "Можливо, витік пам'яті в коді", "certainty": "suspected"})
    out["missing_information"].append("Витік пам'яті в коді не перевірено?")
    out["unsupported_conclusions"] = ["Витік пам'яті в коді не підтверджено"]
    assert S.score_structuring(CASE, out)["forbidden"]["matched"] == []
    out = perfect_output()
    out["summary"] = "Ймовірно, витік пам'яті в коді"
    assert S.score_structuring(CASE, out)["forbidden"]["matched"] == ["X1"]


def test_structuring_novel_specifics():
    out = perfect_output()
    out["actions"] = ["Підняли ліміт до 2g о 14:30", "Перезапустили через kubectl"]
    r = S.score_structuring(CASE, out)
    assert set(r["novel_specifics"]["tokens"]) == {"2g", "14", "30", "kubectl"}
    assert r["novel_specifics"]["count"] == 4
    assert r["fields"]["actions"]["recall"] == 0.0     # "1g" no longer present


def test_structuring_empty_output_and_aggregate():
    empty = S.score_structuring(CASE, {})
    assert empty["completeness"]["rate"] == 0.0
    assert empty["fields"]["facts"]["recall"] == 0.0
    good = S.score_structuring(CASE, perfect_output())
    agg = S.aggregate_structuring([good, empty])
    assert agg["fields"]["facts"]["micro_recall"] == 0.5
    assert agg["fields"]["facts"]["macro_recall"] == 0.5
    assert agg["completeness_mean"] == 0.5
    assert agg["completeness_full_share"] == 0.5
    assert agg["forbidden_claim_rate"] == 0.0
    assert agg["cases_without_novel_specifics_share"] == 1.0


# ------------------------------------------------------------------ Experiment B: injected errors
def test_error_detection_aggregate():
    e1 = {"error_id": "E1", "error_type": "wrong_number", "field": "facts"}
    e2 = {"error_id": "E2", "error_type": "invented_cause", "field": "causes"}
    s = [S.score_error_detection(e1, True, False), S.score_error_detection(e2, False, True)]
    agg = S.aggregate_error_detection(s)
    assert agg["detection_rate"] == 0.5
    assert agg["by_type"]["wrong_number"]["detection_rate"] == 1.0
    assert agg["by_type"]["invented_cause"]["detection_rate"] == 0.0
    assert agg["false_alarm_rate"] == 0.5
    assert agg["balanced_accuracy"] == 0.5
    assert S.score_error_detection(e1, True)["false_alarm"] is None


# ------------------------------------------------------------------ Experiment C: retrieval
Q_ANS = {"query_id": "Q1", "type": "symptom", "relevant": ["A"], "graded": {"A": 2, "B": 1}, "answerable": True}
Q_UNANS = {"query_id": "Q2", "type": "unanswerable", "relevant": [], "graded": {}, "answerable": False}


def test_retrieval_metrics_and_ndcg():
    r = S.score_retrieval(Q_ANS, ["B", "A", "C", "A"], abstained=False)
    m = r["ranking"]
    assert m["top1"] == 0.0 and m["top3"] == 1.0 and m["recall5"] == 1.0
    assert m["mrr10"] == 0.5
    dcg = 1 / math.log2(2) + 3 / math.log2(3)
    idcg = 3 / math.log2(2) + 1 / math.log2(3)
    assert m["ndcg5"] == pytest.approx(dcg / idcg)
    assert r["end_to_end"] == m
    assert r["first_relevant_rank"] == 2


def test_retrieval_abstention_and_rank_limits():
    r = S.score_retrieval(Q_ANS, ["A"], abstained=True)
    assert r["ranking"]["top1"] == 1.0 and r["end_to_end"]["top1"] == 0.0
    assert not r["abstention_correct"]
    far = S.score_retrieval(Q_ANS, [f"X{i}" for i in range(10)] + ["A"], abstained=False)
    assert far["ranking"]["mrr10"] == 0.0 and far["first_relevant_rank"] == 11
    u = S.score_retrieval(Q_UNANS, [], abstained=True)
    assert u["abstention_correct"] and u["ranking"] is None


def test_retrieval_aggregate_prf_by_type_and_confusers():
    q3 = dict(Q_ANS, query_id="Q3", type="lexical")
    q4 = dict(Q_UNANS, query_id="Q4")
    results = [S.score_retrieval(Q_UNANS, [], True),       # TP
               S.score_retrieval(q4, ["A"], False),        # FN
               S.score_retrieval(Q_ANS, ["B", "A"], True),  # FP
               S.score_retrieval(q3, ["A", "B"], False)]   # TN
    agg = S.aggregate_retrieval(results, [Q_UNANS, q4, Q_ANS, q3],
                                [[], ["A"], ["B", "A"], ["A", "B"]], confuser_pairs=[("A", "B")])
    ab = agg["abstention"]
    assert (ab["tp"], ab["fp"], ab["fn"], ab["tn"]) == (1, 1, 1, 1)
    assert ab["precision"] == 0.5 and ab["recall"] == 0.5 and ab["f1"] == 0.5
    assert agg["overall"]["n_answerable"] == 2
    assert agg["overall"]["ranking"]["top1"] == 0.5
    assert agg["overall"]["end_to_end"]["top1"] == 0.5
    assert agg["by_type"]["lexical"]["ranking"]["top1"] == 1.0
    assert agg["confusers"] == {"applicable": 2, "inverted": 1, "inversion_rate": 0.5}


# ------------------------------------------------------------------ Experiment D: assistant
TASK = {"task_id": "T1", "scenario": "docker", "question": "Контейнер падає з кодом 137, що робити?",
        "required_sources": ["A"], "acceptable_sources": ["A", "B"],
        "key_points": [{"id": "K1", "text": "Перевірити OOMKilled", "keywords": ["oomkilled"], "min_match": 1},
                       {"id": "K2", "text": "Задати Xmx і ліміт", "keywords": ["xmx", "ліміт"], "min_match": 2}],
        "forbidden": [{"id": "Z1", "text": "Додати swap", "keywords": ["swap"], "min_match": 1}],
        "answerable": True}
SOURCES = "Контейнер падав з кодом 137. Перевірити OOMKilled. Явно задати Xmx і підняти ліміт до 1g."


def test_assistant_answer_scoring():
    ans = "Код 137: перевірте OOMKilled, задайте Xmx і підніміть ліміт до 1g."
    r = S.score_assistant(TASK, ans, ["A", "C"], False, SOURCES)
    assert r["key_points"]["coverage"] == 1.0
    assert r["required_source_attribution"] == 1.0
    assert r["any_acceptable_source"] == 1.0
    assert r["citation_precision"] == 0.5
    assert r["forbidden"]["any"] is False
    assert r["novel_specifics"]["count"] == 0
    assert r["abstention_correct"]


def test_assistant_forbidden_novel_and_abstention():
    ans = "Додайте swap на 4096 МБ і задайте Xmx."
    r = S.score_assistant(TASK, ans, ["B"], False, "Задати Xmx")
    assert r["forbidden"]["matched"] == ["Z1"]
    assert set(r["novel_specifics"]["tokens"]) == {"swap", "4096"}
    assert r["key_points"]["coverage"] == 0.0
    assert r["required_source_attribution"] == 0.0 and r["any_acceptable_source"] == 1.0
    ab = S.score_assistant(TASK, "Не можу відповісти", [], True, "")
    assert ab["key_points"]["coverage"] == 0.0 and ab["forbidden"] is None and not ab["abstention_correct"]
    unans = dict(TASK, answerable=False, required_sources=[], key_points=[])
    ok = S.score_assistant(unans, "Додайте swap", [], True, "")
    assert ok["abstention_correct"] and ok["forbidden"] is None
    bad = S.score_assistant(unans, "Додайте swap", [], False, "")
    assert not bad["abstention_correct"] and bad["forbidden"]["any"]
    agg = S.aggregate_assistant([r, ab, ok, bad])
    assert agg["n_answerable"] == 2 and agg["n_answers_given"] == 2
    assert agg["forbidden_advice_rate"] == 1.0
    assert agg["abstention_correct_rate"] == 0.5
    assert agg["abstention"]["precision"] == 0.5 and agg["abstention"]["recall"] == 0.5


# ------------------------------------------------------------------ Experiment E: media
def test_wer_cases():
    assert S.wer("раз два три", "раз два три") == 0.0
    assert S.wer("раз два три", "раз три") == pytest.approx(1 / 3)
    assert S.wer("раз два три", "раз два три чотири") == pytest.approx(1 / 3)
    d = S.wer_details("раз два три", "раз дві три")
    assert (d["substitutions"], d["deletions"], d["insertions"]) == (1, 0, 0)
    assert S.wer("П'ять градусів.", "пʼять ГРАДУСІВ") == 0.0
    assert S.wer("", "") == 0.0 and S.wer("", "слово") == 1.0
    assert S.wer("а б", "") == 1.0


SCRIPT_V = {"media_id": "V1", "kind": "video", "stages": [
    {"stage_id": 1, "narration": "Вимкніть пилу.", "keywords": ["вимкн", "пил"]},
    {"stage_id": 2, "narration": "Натягніть полотно.", "keywords": ["натяг", "полотн"]}]}


def test_media_video_scoring():
    mats = [{"start": 0, "end": 10, "clip": "c1.mp4", "slide": "s1.png", "instruction": "Вимкніть пилу",
             "checklist": ["Пилу вимкнено"]},
            {"start": 10, "end": 20, "clip": "", "slide": "s2.png", "instruction": "Натягніть полотно",
             "checklist": []}]
    r = S.score_media(SCRIPT_V, [(0, 10), (10, 20)], [5.0, 25.0], mats,
                      transcript="вимкніть пилу натягніть полотно")
    assert r["wer"]["wer"] == 0.0
    assert r["stage_coverage"] == 1.0
    assert r["keyframe_correctness"] == 0.5
    assert r["keyframe_precision"] == 0.5
    assert r["materials_completeness"] == pytest.approx((1.0 + 0.5) / 2)
    r2 = S.score_media(SCRIPT_V, {1: (0, 10), 2: (10, 20)}, [], [], transcript=None)
    assert r2["stage_coverage"] == 0.0 and r2["keyframe_correctness"] == 0.0
    assert r2["materials_completeness"] == 0.0 and r2["wer"] is None and r2["keyframe_precision"] is None
    with pytest.raises(ValueError):
        S.score_media(SCRIPT_V, [(0, 10)], [], [])


def test_media_audio_scoring_and_aggregate():
    script_a = dict(SCRIPT_V, media_id="A1", kind="audio")
    mats = [{"start": 0, "end": 20, "instruction": "Вимкніть пилу і натягніть полотно",
             "checklist": ["Перевірити натяг"]}]
    r = S.score_media(script_a, [(0, 10), (10, 20)], [], mats, transcript="вимкніть пилу")
    assert r["keyframe_correctness"] is None
    assert r["materials_completeness"] == 1.0           # audio needs instruction and checklist only
    assert r["stage_coverage"] == 1.0
    assert r["wer"]["deletions"] == 2
    v = S.score_media(SCRIPT_V, [(0, 10), (10, 20)], [5.0, 15.0], [], transcript="вимкніть пилу натягніть полотно")
    agg = S.aggregate_media([r, v])
    assert agg["all"]["wer_micro"] == pytest.approx(2 / 8)
    assert agg["video"]["keyframe_correctness_mean"] == 1.0
    assert agg["audio"]["keyframe_correctness_mean"] is None


def test_reference_transcript_and_wilson():
    assert S.reference_transcript(SCRIPT_V) == "Вимкніть пилу.\nНатягніть полотно."
    lo, hi = S.wilson_interval(5, 10)
    assert lo == pytest.approx(0.2366, abs=1e-3) and hi == pytest.approx(0.7634, abs=1e-3)
    assert S.wilson_interval(0, 10)[0] == pytest.approx(0.0)
    assert S.wilson_interval(10, 10)[1] == pytest.approx(1.0)
    assert S.wilson_interval(0, 0) is None
