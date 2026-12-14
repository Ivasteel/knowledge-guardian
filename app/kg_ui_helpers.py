"""Helpers of the Streamlit UI that call the core package (search, live assistant).

Kept outside streamlit_app.py so that they can be tested without a browser."""
from __future__ import annotations

from kg.assistant import answer_question
from kg.retrieval import BM25Index, HybridRetriever, SemanticIndex, rrf
from kg.workflow import card_text


def record_cards(kg, user_id, filters=None):
    """Approved current versions visible to the user, as assistant cards (fields + source text)."""
    cards, docs = {}, []
    labels = {"confirmed": "підтверджено", "suspected": "припущення", "unknown": "не встановлено"}
    for r in kg.visible_records(user_id, {k: v for k, v in (filters or {}).items() if v}):
        v = kg._version(r["record_id"], r["current_version"])
        c = v["content"]
        lines = []
        if c.get("summary"):
            lines.append("Суть: " + c["summary"])
        for k, label in (("facts", "Факти"), ("actions", "Дії"), ("outcomes", "Результат"), ("recommendations", "Поради")):
            if c.get(k):
                lines.append(label + ": " + " ".join(c[k]))
        if c.get("causes"):
            lines.append("Причини: " + " ".join(f"{x['text']} ({labels.get(x['certainty'], x['certainty'])})." for x in c["causes"]))
        if c.get("verified_cause"):
            lines.append("Перевірена причина: " + c["verified_cause"])
        if c.get("safety"):
            lines.append("Вимоги безпеки: " + c["safety"])
        sub = kg.submission(v["source_submission_id"]) if v.get("source_submission_id") else None
        if sub and sub.get("text"):
            lines.append("Вихідний опис працівника: " + sub["text"][:2500])
        text = "\n".join(lines)
        cards[r["record_id"]] = {"id": r["record_id"], "title": r["title"], "text": text,
                                 "digest": c.get("summary") or text[:300]}
        docs.append({"id": r["record_id"], "text": r["title"] + "\n" + card_text(c) + "\n" + (sub["text"] if sub else ""),
                     "fields": {"title": r["title"], "meta": " ".join([r.get("department") or "", r.get("project") or "",
                                                                       " ".join(r["equipment"]), " ".join(r["technology"])]),
                                "fields": card_text(c), "body": sub["text"] if sub else ""}, "meta": {}})
    return cards, docs


def hybrid_search(kg, embedder, user_id, query, filters, params, k=10):
    rp = params["retrieval"]
    cards, docs = record_cards(kg, user_id, filters)
    if not docs:
        return []
    bm = BM25Index(docs, ["title", "meta", "fields", "body"], rp["f3_weights"], rp["bm25_prefix_len"])
    sem = SemanticIndex(embedder, docs, chunk_words=rp["semantic_chunk_words"])
    fused = rrf([bm.search(query, rp["depth"]), sem.search(query, rp["depth"])], rp["rrf_k"], top=k)
    kg.audit(user_id, "search_hybrid", "query", None, details={"query": query, "results": [d for d, _ in fused]})
    return [{"record_id": d, "title": kg.record_row(d)["title"], "score": sc} for d, sc in fused]


def live_answer(kg, llm, embedder, user_id, question, params):
    """The frozen assistant procedure of Experiment E over the records this user may see."""
    rp, ap = params["retrieval"], params["assistant"]
    cards, docs = record_cards(kg, user_id)
    if not docs:
        return None
    bm = BM25Index(docs, ["title", "meta", "fields", "body"], rp["f3_weights"], rp["bm25_prefix_len"])
    sem = SemanticIndex(embedder, docs, chunk_words=rp["semantic_chunk_words"])
    retr = HybridRetriever(bm, sem, rrf_k=rp["rrf_k"], depth=rp["depth"], abstain_sem=ap["retrieval_abstain_sem"])
    r = answer_question(llm, retr, cards, question, k=ap["k"], max_tokens=ap["max_tokens"],
                        max_chars_per_card=ap["max_chars_per_card"], relevance=ap["relevance_check"],
                        meta={"source": "ui"})
    kg.audit(user_id, "ask_assistant", "query", None, details={"question": question, "cited": r["cited"],
                                                              "abstained": r["abstained"]})
    if r["abstained"]:
        kg.log_gap("assistant_abstention", question, user_id=user_id)
    return r
