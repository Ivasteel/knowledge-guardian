"""UI helper functions (search and live assistant) on a small database with stub models."""
import numpy as np

import kg_ui_helpers as H
from kg.workflow import CHECKLIST, KnowledgeGuardian

YES = {k: "так" for k in CHECKLIST}
PARAMS = {"retrieval": {"f3_weights": [3.0, 2.0, 1.5, 1.0], "bm25_prefix_len": 6, "semantic_chunk_words": 80,
                        "depth": 30, "rrf_k": 60},
          "assistant": {"retrieval_abstain_sem": -1.0, "k": 3, "max_tokens": 100, "max_chars_per_card": 2500,
                        "relevance_check": True}}


class StubEmbedder:
    def _v(self, texts):
        out = np.zeros((len(texts), 64), dtype=np.float32)
        for i, t in enumerate(texts):
            for w in t.lower().split():
                out[i, hash(w[:5]) % 64] += 1
        n = np.linalg.norm(out, axis=1, keepdims=True)
        return out / np.maximum(n, 1e-6)

    def encode_passages(self, texts):
        return self._v(texts)

    def encode_queries(self, texts):
        return self._v(texts)


class StubLLM:
    def chat(self, system, user, max_tokens, purpose, meta=None):
        if purpose == "assistant_relevance":
            return {"response": '{"relevant": ["R1"]}', "seconds": 0.0, "finish_reason": "stop"}
        return {"response": "1. Провести навчання детектора на продукті [R1]", "seconds": 0.0, "finish_reason": "stop"}


def test_search_and_live_answer_respect_access(tmp_path):
    kg = KnowledgeGuardian(tmp_path / "kg.sqlite")
    kg.add_user("m1", "Керівник", "manager", "D1")
    kg.add_user("r1", "Фахівець", "reviewer", "D1")
    kg.add_user("c1", "Координатор", "coordinator")
    kg.add_user("e1", "Автор", "employee", "D1")
    kg.add_user("x1", "Сторонній", "employee", "D2")
    t = kg.assign_task("m1", "e1", "Металодетектор бракує пачки")
    s = kg.submit("e1", t, "text", "Після переналагодження металодетектор бракував пачки, допомогло навчання детектора.")
    out = {"summary": "Хибна відбраковка металодетектором", "facts": ["детектор бракував пачки"], "causes": [],
           "actions": ["навчання детектора"], "outcomes": [], "recommendations": [], "missing_information": [],
           "unsupported_conclusions": []}
    kg.create_ai_draft(s, out, {}, {"model_id": "stub"}, access_level="department", record_id="R1")
    kg.send_to_review("c1", "R1")
    kg.review("r1", "R1", YES)
    hits = H.hybrid_search(kg, StubEmbedder(), "e1", "металодетектор бракує", {}, PARAMS)
    assert hits and hits[0]["record_id"] == "R1"
    assert H.hybrid_search(kg, StubEmbedder(), "x1", "металодетектор бракує", {}, PARAMS) == []
    r = H.live_answer(kg, StubLLM(), StubEmbedder(), "e1", "детектор бракує пачки", PARAMS)
    assert r["cited"] == ["R1"] and not r["abstained"]
    assert H.live_answer(kg, StubLLM(), StubEmbedder(), "x1", "детектор бракує пачки", PARAMS) is None
