"""Text utilities for Ukrainian: tokens, light stems, numbers, technical tokens, hedges."""
from __future__ import annotations

import re

APOS = "'’ʼ`"
TOKEN_RE = re.compile(r"[0-9]+(?:[.,][0-9]+)*|[A-Za-z0-9_][A-Za-z0-9_.\-/]*[A-Za-z0-9_]|[A-Za-z]|[^\W\d_]+(?:['’ʼ][^\W\d_]+)*",
                      re.UNICODE)
NUM_RE = re.compile(r"(?<![\w.,])\d+(?:[.,]\d+)?")
LATIN_RE = re.compile(r"\b[A-Za-z][A-Za-z0-9_.\-]*[A-Za-z0-9]\b|\b[A-Za-z]\b")
SENT_RE = re.compile(r"(?<=[.!?…])\s+|\n+")

STOP = set("""і й та а але або чи що щоб як коли де там тут це цей ця ці той та те ті так ні не ну от ось
в у на з із зі до від по за під над про при для без через між після перед ще вже лише тільки навіть
я ми ти ви він вона воно вони його її їх мене мені нам нас вам вас йому їй їм собі себе свій своя своє свої
мій моя моє мої наш наша наше наші був була було були буде будуть є бути
який яка яке які котрий якщо то тоді потім ж же би б бо тому мабуть ніби типу коротше значить взагалі
просто ось там дуже трохи якось десь щось хтось усе все всі весь вся
""".split())

HEDGES = ["мабуть", "можливо", "здається", "напевно", "ймовірно", "імовірно", "припуска", "підозр",
          "схоже", "не впевнен", "невпевнен", "не знаю", "не зрозуміло", "незрозуміло", "може бути",
          "думаю", "гадаю", "не перевіря", "не встановил", "не з'ясува", "не з’ясува", "версія"]


def norm(text: str) -> str:
    t = (text or "").lower()
    for a in APOS:
        t = t.replace(a, "'")
    return t


def tokens(text: str) -> list[str]:
    return [m.group(0).strip(".-/") for m in TOKEN_RE.finditer(norm(text)) if m.group(0).strip(".-/")]


def content_tokens(text: str) -> list[str]:
    return [t for t in tokens(text) if t not in STOP and (len(t) > 2 or t.isdigit())]


def stem(tok: str, n: int = 5) -> str:
    if tok.isdigit() or re.match(r"^[a-z0-9_.\-/]+$", tok):
        return tok
    return tok[:n]


def stems(text: str, n: int = 5) -> set[str]:
    return {stem(t, n) for t in content_tokens(text)}


def numbers(text: str) -> set[str]:
    return {m.group(0).replace(",", ".") for m in NUM_RE.finditer(text or "")}


def latin_tokens(text: str) -> set[str]:
    return {m.group(0).lower() for m in LATIN_RE.finditer(text or "") if len(m.group(0)) > 1}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in SENT_RE.split(text or "") if s and s.strip()]


def has_hedge(text: str) -> bool:
    t = norm(text)
    return any(h in t for h in HEDGES)


def support_ratio(statement: str, source: str, n: int = 5) -> float:
    s = stems(statement, n)
    if not s:
        return 1.0
    src = stems(source, n)
    return len(s & src) / len(s)


def best_sentence(statement: str, source: str, n: int = 5) -> tuple[str, float]:
    st = stems(statement, n)
    best, score = "", 0.0
    for sent in sentences(source):
        ss = stems(sent, n)
        if not ss or not st:
            continue
        sc = len(st & ss) / len(st)
        if sc > score:
            best, score = sent, sc
    return best, score
