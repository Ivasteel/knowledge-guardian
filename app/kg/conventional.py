"""Baselines without generative AI for Experiment F.

F1 conventional document storage: raw texts, keyword search (BM25), the answer is
the best-matching excerpt of the top document.
F2 structured knowledge management without generative AI: template/rule-based field
extraction from the narrative, form metadata, field-weighted BM25; the answer is
the extracted actions and recommendations of the top record.
"""
from __future__ import annotations

import re

from . import textutil

CUES = {
    "recommendations": ["треба", "потрібно", "варто", "раджу", "радив", "рекоменд", "наступного разу",
                        "на майбутнє", "краще", "не можна", "обов'язково", "слід ", "пропоную", "щоб не",
                        "має бути", "раю", "не забува", "завжди"],
    "causes": ["через", "причин", "бо ", "тому що", "оскільки", "спричин", "винн", "мабуть", "можливо",
               "здається", "підозр", "схоже", "напевно", "ймовірно", "думаю", "гадаю", "версія"],
    "outcomes": ["після цього", "запрацюва", "відновил", "в результаті", "у результаті", "у підсумку",
                 "в підсумку", "нормально", "пройшло", "зникл", "зник ", "вирішил", "допомогл", "стабільн",
                 "повернул", "все ок", "запустил", "закінчил", "втрат", "простій", "простояв"],
    "actions": ["перезапуст", "перевір", "зупини", "замін", "почист", "відкот", "додав", "додали", "зміни",
                "налашт", "оновил", "оновив", "видали", "скину", "промил", "відкри", "закри", "відкалібр",
                "підтягн", "зроби", "поміня", "переключ", "вимкн", "увімкн", "відключ", "підключ",
                "перебра", "перезібра", "переписа", "викликал", "викликав", "подзвони", "написав", "написала",
                "відкатив", "відкатили", "прогнал", "прогнав", "розібра", "зібрав", "зібрали", "запустив"],
    "facts": ["помилк", "впав", "впало", "впала", "з'явил", "показ", "побачи", "помітил", "помітив",
              "не запуска", "повідомл", "алерт", "температур", "тиск", "висвіти", "горі", "зависа", "пада",
              "лог", "журнал", "стоял", "не працю", "сигнал", "аварі", "брак", "відхилен"],
}
CONFIRMED = ["підтверд", "точно", "з'ясува", "встановил", "перевірили, що", "довели"]
UNKNOWN = ["не знаю", "невідомо", "не з'ясува", "не зрозуміл", "незрозуміл", "хто його знає", "не встановил"]
DATE_RE = re.compile(r"\d{1,2}[:.]\d{2}|\b(?:січ|лют|берез|квіт|трав|черв|лип|серп|верес|жовт|листопад|груд)\w*|"
                     r"\bвчора\b|\bпозавчора\b|\bзранку\b|\bвранці\b|\bввечері\b|\bвночі\b|\bо\s+\w+\s+годин",
                     re.IGNORECASE)

MISSING_TEMPLATES = {
    "date": "Коли саме сталася ситуація (дата і час)?",
    "cause": "Чи підтверджено причину і хто її перевірив?",
    "outcome": "Чим закінчилася ситуація, чи відновлено нормальну роботу?",
    "values": "Які точні значення параметрів, версії або показники?",
    "recommendation": "Що зробити, щоб ситуація не повторилася?",
    "equipment": "Яке саме обладнання або система були задіяні?",
    "who": "Хто виявив проблему і кого залучали?",
}


def _has(sent_norm: str, cues) -> bool:
    return any(c in sent_norm for c in cues)


def _is_action(sn: str) -> bool:
    if _has(sn, CUES["actions"]):
        return True
    toks = textutil.tokens(sn)
    if any(t in ("я", "ми") for t in toks):
        return any(len(t) > 4 and re.search(r"(?:в|ла|ли|лося)$", t) for t in toks)
    return False


def rule_extract(narrative: str, title: str = "", metadata: dict | None = None) -> dict:
    out = {"summary": "", "facts": [], "causes": [], "actions": [], "outcomes": [], "recommendations": [],
           "missing_information": [], "unsupported_conclusions": [],
           "metadata": {"equipment": list((metadata or {}).get("equipment") or []),
                        "technology": list((metadata or {}).get("technology") or [])}}
    sents = textutil.sentences(narrative)
    for s in sents:
        sn = " " + textutil.norm(s) + " "
        if _has(sn, CUES["recommendations"]):
            out["recommendations"].append(s)
        elif _has(sn, CUES["causes"]):
            if _has(sn, UNKNOWN):
                cert = "unknown"
            elif textutil.has_hedge(sn):
                cert = "suspected"
            elif _has(sn, CONFIRMED):
                cert = "confirmed"
            else:
                cert = "suspected"
            out["causes"].append({"text": s, "certainty": cert})
        elif _has(sn, CUES["outcomes"]):
            out["outcomes"].append(s)
        elif _is_action(sn):
            out["actions"].append(s)
        elif _has(sn, CUES["facts"]) or textutil.numbers(s) or textutil.latin_tokens(s):
            out["facts"].append(s)
    first = out["facts"][0] if out["facts"] else (sents[0] if sents else "")
    out["summary"] = (title + ". " if title else "") + first
    # template missing-information flags
    miss = []
    if not DATE_RE.search(narrative):
        miss.append(MISSING_TEMPLATES["date"])
    if not any(c["certainty"] == "confirmed" for c in out["causes"]):
        miss.append(MISSING_TEMPLATES["cause"])
    if not out["outcomes"]:
        miss.append(MISSING_TEMPLATES["outcome"])
    if not textutil.numbers(narrative):
        miss.append(MISSING_TEMPLATES["values"])
    if not out["recommendations"]:
        miss.append(MISSING_TEMPLATES["recommendation"])
    if not out["metadata"]["equipment"] and not out["metadata"]["technology"]:
        miss.append(MISSING_TEMPLATES["equipment"])
    miss.append(MISSING_TEMPLATES["who"])
    out["missing_information"] = miss
    return out


def best_excerpt(query: str, text: str, max_sents: int = 3) -> str:
    """F1 answer: window of up to max_sents consecutive sentences with the highest query-stem overlap."""
    sents = textutil.sentences(text)
    q = textutil.stems(query)
    best, score = "", -1.0
    for i in range(len(sents)):
        for j in range(i + 1, min(len(sents), i + max_sents) + 1):
            win = " ".join(sents[i:j])
            sc = len(q & textutil.stems(win)) - 0.01 * (j - i)
            if sc > score:
                best, score = win, sc
    return best


def fields_answer(card: dict) -> str:
    """F2 answer: extracted actions and recommendations of the top record."""
    parts = []
    if card.get("actions"):
        parts.append("Дії: " + " ".join(card["actions"]))
    if card.get("recommendations"):
        parts.append("Поради: " + " ".join(card["recommendations"]))
    if not parts and card.get("facts"):
        parts.append(" ".join(card["facts"][:3]))
    return "\n".join(parts)
