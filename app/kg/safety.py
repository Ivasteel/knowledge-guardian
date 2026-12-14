"""Detection of generated commands (docker, git, SQL, shell). They are displayed as
text with a warning and are never executed by the prototype."""
from __future__ import annotations

import re

WARNING_UK = ("Увага: команду підготовлено автоматично і показано лише як текст. Прототип її не виконує. "
              "Перед застосуванням її має перевірити відповідальний фахівець.")

CMD_PATTERNS = [
    re.compile(r"`([^`\n]{2,200})`"),
    re.compile(r"(?im)^\s*(?:\$\s*)?((?:sudo\s+)?(?:docker|docker-compose|kubectl|git|psql|mysql|systemctl|"
               r"curl|ssh|scp|rm|chmod|chown|pip|npm|helm|airflow|dbt|python|bash|sh)\b[^\n]*)$"),
    re.compile(r"(?i)\b((?:SELECT|UPDATE|DELETE\s+FROM|INSERT\s+INTO|ALTER\s+TABLE|DROP\s+TABLE|TRUNCATE)\b[^\n;]*;?)"),
    re.compile(r"(?i)\b((?:docker|git|kubectl)\s+[a-z\-]+(?:\s+[^\s,.;]+){0,6})"),
]


def find_commands(text: str) -> list[str]:
    found = []
    for pat in CMD_PATTERNS:
        for m in pat.finditer(text or ""):
            c = m.group(1).strip()
            if c and c not in found:
                found.append(c)
    return found


def mark_commands(text: str) -> dict:
    cmds = find_commands(text)
    return {"text": text, "commands": cmds, "warning": WARNING_UK if cmds else None, "executed": False}
