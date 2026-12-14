"""Simulated research roles and permission rules (enforced in the core layer).

Roles: manager (керівник), employee (працівник), reviewer (фахівець з перевірки),
coordinator (координатор знань, also platform administrator), system (the
prototype itself, e.g. the AI structuring step). No real authentication: the
research user is chosen in the UI, but every core operation checks the rules
below and writes allowed and denied attempts to the audit log.
"""
from __future__ import annotations

ROLE_LABELS_UK = {
    "manager": "Керівник",
    "employee": "Працівник",
    "reviewer": "Фахівець з перевірки",
    "coordinator": "Координатор знань",
    "system": "Система (прототип)",
}

# action -> roles that may perform it (further object-level rules in can())
ACTION_ROLES = {
    "assign_task": {"manager"},
    "submit": {"employee", "coordinator"},
    "ai_structure": {"system", "coordinator"},
    "view_draft": {"reviewer", "coordinator", "system"},
    "edit_draft": {"reviewer", "coordinator"},
    "send_to_review": {"coordinator", "system", "reviewer"},
    "review": {"reviewer"},
    "approve": {"reviewer"},
    "start_revision": {"reviewer", "coordinator", "employee"},
    "archive": {"coordinator"},
    "view_approved": {"manager", "employee", "reviewer", "coordinator", "system"},
    "search": {"manager", "employee", "reviewer", "coordinator", "system"},
    "ask_assistant": {"manager", "employee", "reviewer", "coordinator", "system"},
    "deactivate_user": {"coordinator", "manager"},
    "generate_recommendations": {"coordinator", "manager", "system"},
    "decide_recommendation": {"manager"},
    "create_measure": {"manager"},
    "view_dashboard": {"manager", "coordinator"},
    "view_audit": {"manager", "coordinator"},
    "resolve_qr": {"manager", "employee", "reviewer", "coordinator", "system"},
}


class PermissionDenied(Exception):
    """Raised when a simulated user tries an action that the rules forbid."""


def can_view_approved(user: dict, record: dict) -> bool:
    """Access rule for approved (current) versions.

    public: every active user; department: same department, plus the coordinator;
    restricted: the author, the coordinator, and managers/reviewers of the same department.
    """
    if not user.get("active"):
        return False
    if user["role"] in ("coordinator", "system"):
        return True
    level = record["access_level"]
    same_dept = (user.get("department") or "") == (record.get("department") or "")
    if level == "public":
        return True
    if level == "department":
        return same_dept
    if level == "restricted":
        if user["user_id"] == record["author_id"]:
            return True
        return same_dept and user["role"] in ("manager", "reviewer")
    return False


def role_allows(user: dict, action: str) -> bool:
    return bool(user.get("active")) and user["role"] in ACTION_ROLES.get(action, set())
