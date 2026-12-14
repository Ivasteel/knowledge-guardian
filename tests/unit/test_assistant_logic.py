"""Assistant control flow with a stub model (no real model is loaded)."""
from kg import assistant, prompts


class StubLLM:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, system, user, max_tokens, purpose, meta=None):
        self.calls.append(purpose)
        return {"response": self.replies.pop(0), "seconds": 0.01, "finish_reason": "stop"}


class StubRetriever:
    def __init__(self, ids, abstain=False):
        self.ids, self.abstain = ids, abstain

    def search(self, q, k=3, filters=None):
        return {"results": [(i, 1.0) for i in self.ids], "abstain": self.abstain,
                "signals": {"sem_top1": 0.9, "bm25_top1": 5.0}}


CARDS = {"IT-01": {"id": "IT-01", "title": "Redis", "text": "Дії: додати redis у мережу backend"},
         "IT-02": {"id": "IT-02", "title": "Flyway", "text": "Дії: перейменувати міграцію"}}


def test_cited_ids_and_abstention():
    assert assistant.cited_ids("1. Крок [IT-01]. 2. Крок [IT-01, IT-02]", CARDS) == ["IT-01", "IT-02"]
    assert assistant.is_abstention(prompts.ABSTAIN_TEXT)
    assert not assistant.is_abstention("1. Перевірити мережу [IT-01]")


def test_retrieval_guard_abstains_without_model_call():
    llm = StubLLM([])
    r = assistant.answer_question(llm, StubRetriever(["IT-01"], abstain=True), CARDS, "питання")
    assert r["abstained"] and r["abstained_by"] == "retrieval" and llm.calls == []


def test_relevance_check_selects_cards_and_answer_cites():
    llm = StubLLM(['{"relevant": ["IT-01"]}', "1. Додати redis у мережу backend [IT-01]\n`docker network inspect backend`"])
    r = assistant.answer_question(llm, StubRetriever(["IT-01", "IT-02"]), CARDS, "redis не видно", relevance=True)
    assert llm.calls == ["assistant_relevance", "assistant"]
    assert not r["abstained"] and r["cited"] == ["IT-01"] and r["commands"]


def test_relevance_check_empty_means_abstention():
    llm = StubLLM(['{"relevant": []}'])
    r = assistant.answer_question(llm, StubRetriever(["IT-01"]), CARDS, "кластер", relevance=True)
    assert r["abstained"] and r["abstained_by"] == "relevance_check"
