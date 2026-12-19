"""Managerial workflow of the mechanism: tasks, submissions, AI drafts, review,
approval, access, versions, QR, deactivation, recommendations, gaps, audit.

Every public method takes the acting (simulated) user id and checks permissions
here, in the core layer. Denied attempts raise PermissionDenied and are logged.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
from pathlib import Path

from . import db
from .config import portable_path
from .roles import PermissionDenied, can_view_approved, role_allows

# Knowledge card (tables Д.3/Д.4): fields that must be present in every draft
MANDATORY_DRAFT_FIELDS = [
    "record_id", "version", "kind", "classification", "situation", "facts", "actions",
    "source", "ai_marking", "state", "access_level",
]

# Д.6 review checklist criteria (keys) with Ukrainian labels
CHECKLIST = {
    "practice": "Відповідність практиці",
    "completeness": "Повнота",
    "safety": "Безпека",
    "compliance": "Нормативна відповідність",
    "ai_fragments": "Фрагменти, підготовлені із застосуванням штучного інтелекту",
    "facts_vs_assumptions": "Факти і припущення",
    "actuality": "Актуальність",
    "clarity": "Зрозумілість",
}
CHECK_VALUES = ("так", "ні", "доопрацювати")

STATE_LABELS_UK = {
    "draft": "Чернетка", "review": "Перевірка", "approved": "Чинний",
    "revision": "Перегляд", "archived": "Архів",
}

CONTENT_FIELDS = ["summary", "facts", "causes", "actions", "outcomes", "recommendations",
                  "missing_information", "unsupported_conclusions"]


class WorkflowError(Exception):
    pass


class KnowledgeGuardian:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        self.conn = db.connect(db_path)
        self._ensure_system_user()

    # ------------------------------------------------------------------ basics
    def _ensure_system_user(self):
        self.conn.execute(
            "INSERT OR IGNORE INTO users(user_id,name,role,department,active) VALUES "
            "('kg_system','Knowledge Guardian (прототип)','system',NULL,1)")
        self.conn.commit()

    def audit(self, actor_id, action, object_type=None, object_id=None, allowed=True, details=None):
        role = None
        if actor_id:
            r = self.conn.execute("SELECT role FROM users WHERE user_id=?", (actor_id,)).fetchone()
            role = r["role"] if r else None
        self.conn.execute(
            "INSERT INTO audit_log(ts,actor_id,role,action,object_type,object_id,allowed,details) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (db.utcnow(), actor_id, role, action, object_type, object_id, 1 if allowed else 0,
             db.dumps(details) if details is not None else None))
        self.conn.commit()

    def user(self, user_id) -> dict:
        r = self.conn.execute("SELECT * FROM users WHERE user_id=?", (user_id,)).fetchone()
        if r is None:
            raise WorkflowError(f"unknown user {user_id}")
        return dict(r)

    def _deny(self, actor_id, action, object_type, object_id, reason):
        self.audit(actor_id, action, object_type, object_id, allowed=False, details={"reason": reason})
        raise PermissionDenied(f"{action} denied for {actor_id}: {reason}")

    def _require(self, actor_id, action, object_type=None, object_id=None) -> dict:
        u = self.user(actor_id)
        if not u["active"]:
            self._deny(actor_id, action, object_type, object_id, "user deactivated")
        if not role_allows(u, action):
            self._deny(actor_id, action, object_type, object_id, f"role {u['role']} not permitted")
        return u

    def add_user(self, user_id, name, role, department=None, active=True):
        self.conn.execute(
            "INSERT OR REPLACE INTO users(user_id,name,role,department,active) VALUES (?,?,?,?,?)",
            (user_id, name, role, department, 1 if active else 0))
        self.conn.commit()
        self.audit("kg_system", "add_user", "user", user_id, details={"role": role, "department": department})

    def users(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM users ORDER BY role, user_id")]

    def deactivate_user(self, actor_id, user_id):
        self._require(actor_id, "deactivate_user", "user", user_id)
        self.conn.execute("UPDATE users SET active=0 WHERE user_id=?", (user_id,))
        self.conn.commit()
        self.audit(actor_id, "deactivate_user", "user", user_id)

    # ------------------------------------------------------------------ tasks
    def _new_id(self, prefix):
        return f"{prefix}-{secrets.token_hex(4)}"

    def assign_task(self, manager_id, assignee_id, title, description="", kind="incident",
                    department=None, project=None, due_date=None, task_id=None) -> str:
        self._require(manager_id, "assign_task", "task", task_id)
        assignee = self.user(assignee_id)
        if not assignee["active"]:
            self._deny(manager_id, "assign_task", "task", task_id, "assignee deactivated")
        task_id = task_id or self._new_id("TASK")
        self.conn.execute(
            "INSERT INTO documentation_tasks(task_id,title,description,kind,assigned_by,assignee,"
            "department,project,due_date,status,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (task_id, title, description, kind, manager_id, assignee_id,
             department or assignee["department"], project, due_date, "assigned", db.utcnow()))
        self.conn.commit()
        self.audit(manager_id, "assign_task", "task", task_id, details={"assignee": assignee_id, "title": title})
        return task_id

    def tasks(self, status=None):
        q = "SELECT * FROM documentation_tasks"
        args = ()
        if status:
            q += " WHERE status=?"
            args = (status,)
        return [dict(r) for r in self.conn.execute(q + " ORDER BY created_at", args)]

    # ------------------------------------------------------------- submissions
    def register_media(self, path, kind, duration_s=None, derived=None, media_id=None) -> str:
        p = Path(path)
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        media_id = media_id or self._new_id("MEDIA")
        stored = portable_path(p)  # relative to the prototype folder when inside it
        self.conn.execute(
            "INSERT OR REPLACE INTO media_files(media_id,kind,path,sha256,duration_s,synthetic,derived_json,created_at) "
            "VALUES (?,?,?,?,?,1,?,?)",
            (media_id, kind, stored, h, duration_s, db.dumps(derived or {}), db.utcnow()))
        self.conn.commit()
        self.audit("kg_system", "register_media", "media", media_id, details={"sha256": h, "path": stored})
        return media_id

    def submit(self, author_id, task_id, kind, text, media_id=None, source_case_id=None) -> str:
        u = self._require(author_id, "submit", "task", task_id)
        if task_id:
            t = self.conn.execute("SELECT * FROM documentation_tasks WHERE task_id=?", (task_id,)).fetchone()
            if t is None:
                raise WorkflowError("unknown task")
            if t["assignee"] != author_id:
                self._deny(author_id, "submit", "task", task_id, "not the assignee of the task")
        if kind not in ("text", "audio", "video"):
            raise WorkflowError("kind must be text|audio|video")
        if not (text or "").strip():
            raise WorkflowError("empty submission")
        sid = self._new_id("SUB")
        self.conn.execute(
            "INSERT INTO submissions(submission_id,task_id,author_id,kind,text,media_id,source_case_id,created_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (sid, task_id, author_id, kind, text, media_id, source_case_id, db.utcnow()))
        if task_id:
            self.conn.execute("UPDATE documentation_tasks SET status='submitted' WHERE task_id=?", (task_id,))
        self.conn.commit()
        self.audit(author_id, "submit", "submission", sid, details={"task": task_id, "kind": kind, "media": media_id})
        return sid

    def submission(self, submission_id) -> dict:
        r = self.conn.execute("SELECT * FROM submissions WHERE submission_id=?", (submission_id,)).fetchone()
        return dict(r) if r else None

    # ---------------------------------------------------------------- drafts
    def create_ai_draft(self, submission_id, structured: dict, flags: dict, model_info: dict,
                        access_level="department", actor_id="kg_system", record_id=None,
                        title=None, metadata=None, kind="incident_card") -> str:
        self._require(actor_id, "ai_structure", "submission", submission_id)
        sub = self.submission(submission_id)
        if sub is None:
            raise WorkflowError("unknown submission")
        task = None
        if sub["task_id"]:
            task = dict(self.conn.execute("SELECT * FROM documentation_tasks WHERE task_id=?",
                                          (sub["task_id"],)).fetchone())
        author = self.user(sub["author_id"])
        meta = dict(metadata or {})
        department = meta.get("department") or (task or {}).get("department") or author["department"]
        project = meta.get("project") or (task or {}).get("project")
        ai_meta = structured.get("metadata") or {}
        equipment = sorted(set((meta.get("equipment") or []) + list(ai_meta.get("equipment") or [])))
        technology = sorted(set((meta.get("technology") or []) + list(ai_meta.get("technology") or [])))
        record_id = record_id or self._new_id("KG")
        title = title or (task or {}).get("title") or (structured.get("summary") or "")[:80]
        ai_fields = [f for f in CONTENT_FIELDS if structured.get(f)]
        content = {
            "kind": kind,
            "title": title,
            "situation": structured.get("summary", ""),
            "summary": structured.get("summary", ""),
            "facts": structured.get("facts", []),
            "causes": structured.get("causes", []),
            "verified_cause": None,
            "actions": structured.get("actions", []),
            "outcomes": structured.get("outcomes", []),
            "recommendations": structured.get("recommendations", []),
            "missing_information": structured.get("missing_information", []),
            "unsupported_conclusions": structured.get("unsupported_conclusions", []),
            "safety": "",
            "classification": {"department": department, "project": project,
                               "equipment": equipment, "technology": technology},
            "source": {"author_id": author["user_id"], "author_name": author["name"],
                       "submission_id": submission_id, "submission_kind": sub["kind"],
                       "media_id": sub["media_id"], "date": meta.get("date") or sub["created_at"][:10],
                       "source_case_id": sub["source_case_id"]},
            "ai_marking": {"generated_by": model_info.get("model_id"), "revision": model_info.get("revision"),
                           "fields": ai_fields, "human_reviewed": False,
                           "label_uk": "Проєкт підготовлено із застосуванням штучного інтелекту; до перевірки недоступний користувачам"},
        }
        now = db.utcnow()
        self.conn.execute(
            "INSERT INTO records(record_id,title,kind,department,project,equipment,technology,author_id,"
            "access_level,state,current_version,latest_version,task_id,source_case_id,created_at) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,NULL,1,?,?,?)",
            (record_id, title, kind, department, project, db.dumps(equipment), db.dumps(technology),
             author["user_id"], access_level, "draft", sub["task_id"], sub["source_case_id"], now))
        self.conn.execute(
            "INSERT INTO record_versions(record_id,version,content_json,ai_generated,ai_fields,flags_json,"
            "source_submission_id,created_by,created_at,change_note,status) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (record_id, 1, db.dumps(content), 1, db.dumps(ai_fields), db.dumps(flags or {}),
             submission_id, actor_id, now, "Проєкт картки підготовлено автоматично", "draft"))
        self.conn.commit()
        self.audit(actor_id, "ai_draft_created", "record", record_id,
                   details={"submission": submission_id, "model": model_info})
        return record_id

    def record_row(self, record_id) -> dict:
        r = self.conn.execute("SELECT * FROM records WHERE record_id=?", (record_id,)).fetchone()
        if r is None:
            raise WorkflowError(f"unknown record {record_id}")
        d = dict(r)
        d["equipment"] = json.loads(d["equipment"])
        d["technology"] = json.loads(d["technology"])
        return d

    def _version(self, record_id, version) -> dict:
        r = self.conn.execute("SELECT * FROM record_versions WHERE record_id=? AND version=?",
                              (record_id, version)).fetchone()
        if r is None:
            raise WorkflowError("unknown version")
        d = dict(r)
        d["content"] = json.loads(d.pop("content_json"))
        d["ai_fields"] = json.loads(d["ai_fields"])
        d["flags"] = json.loads(d.pop("flags_json"))
        return d

    def draft_for_review(self, actor_id, record_id) -> dict:
        """Latest (unapproved) version: only reviewer/coordinator may see it."""
        self._require(actor_id, "view_draft", "record", record_id)
        rec = self.record_row(record_id)
        v = self._version(record_id, rec["latest_version"])
        self.audit(actor_id, "view_draft", "record", record_id, details={"version": v["version"]})
        return {"record": rec, "version": v}

    def send_to_review(self, actor_id, record_id):
        self._require(actor_id, "send_to_review", "record", record_id)
        rec = self.record_row(record_id)
        self.conn.execute("UPDATE record_versions SET status='in_review' WHERE record_id=? AND version=?",
                          (record_id, rec["latest_version"]))
        new_state = "review" if rec["current_version"] is None else "revision"
        self.conn.execute("UPDATE records SET state=? WHERE record_id=?", (new_state, record_id))
        if rec["task_id"]:
            self.conn.execute("UPDATE documentation_tasks SET status='in_review' WHERE task_id=?", (rec["task_id"],))
        self.conn.commit()
        self.audit(actor_id, "send_to_review", "record", record_id, details={"version": rec["latest_version"]})

    def edit_draft(self, actor_id, record_id, changes: dict, note="Редагування фахівцем з перевірки") -> int:
        """Reviewer edits create a new immutable version; edited fields lose the AI mark."""
        self._require(actor_id, "edit_draft", "record", record_id)
        rec = self.record_row(record_id)
        latest = self._version(record_id, rec["latest_version"])
        if latest["status"] == "approved":
            raise WorkflowError("use start_revision to change an approved version")
        content = json.loads(json.dumps(latest["content"]))
        content.update(changes)
        ai_fields = [f for f in latest["ai_fields"] if f not in changes]
        content["ai_marking"] = dict(content.get("ai_marking", {}), fields=ai_fields,
                                     human_edited=sorted(set(content.get("ai_marking", {}).get("human_edited", []))
                                                         | set(changes)))
        newv = rec["latest_version"] + 1
        self.conn.execute(
            "INSERT INTO record_versions(record_id,version,content_json,ai_generated,ai_fields,flags_json,"
            "source_submission_id,created_by,created_at,change_note,status) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (record_id, newv, db.dumps(content), 1 if ai_fields else 0, db.dumps(ai_fields),
             db.dumps(latest["flags"]), latest["source_submission_id"], actor_id, db.utcnow(), note,
             "in_review" if latest["status"] == "in_review" else "draft"))
        self.conn.execute("UPDATE record_versions SET status='superseded' WHERE record_id=? AND version=?",
                          (record_id, latest["version"]))
        self.conn.execute("UPDATE records SET latest_version=? WHERE record_id=?", (newv, record_id))
        self.conn.commit()
        self.audit(actor_id, "edit_draft", "record", record_id, details={"new_version": newv, "fields": sorted(changes)})
        return newv

    # ------------------------------------------------------------- review
    def review(self, reviewer_id, record_id, checklist: dict, comment="", verified_cause=None, safety=None) -> str:
        """Д.6 checklist. All 'так' -> approve (publication); any 'доопрацювати' -> rework; else reject."""
        u = self._require(reviewer_id, "review", "record", record_id)
        rec = self.record_row(record_id)
        if rec["author_id"] == reviewer_id:
            self._deny(reviewer_id, "review", "record", record_id, "reviewer cannot review own record")
        if rec["state"] not in ("review", "revision"):
            self._deny(reviewer_id, "review", "record", record_id, f"record not in review (state={rec['state']})")
        missing = [k for k in CHECKLIST if k not in checklist]
        bad = [k for k, v in checklist.items() if v not in CHECK_VALUES]
        if missing or bad:
            raise WorkflowError(f"checklist incomplete or invalid: missing={missing} bad={bad}")
        version = rec["latest_version"]
        if all(checklist[k] == "так" for k in CHECKLIST):
            decision = "approve"
        elif any(checklist[k] == "доопрацювати" for k in CHECKLIST):
            decision = "rework"
        else:
            decision = "reject"
        if decision == "approve" and (verified_cause is not None or safety is not None):
            changes = {}
            if verified_cause is not None:
                changes["verified_cause"] = verified_cause
            if safety is not None:
                changes["safety"] = safety
            version = self.edit_draft(reviewer_id, record_id, changes, note="Перевірену причину і вимоги безпеки внесено фахівцем")
        self.conn.execute(
            "INSERT INTO reviews(record_id,version,reviewer_id,checklist_json,decision,comment,decided_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (record_id, version, reviewer_id, db.dumps(checklist), decision, comment, db.utcnow()))
        self.conn.commit()
        self.audit(reviewer_id, "review", "record", record_id, details={"version": version, "decision": decision})
        if decision == "approve":
            self._after_expert_approval(reviewer_id, record_id, version)
        elif decision == "rework":
            self.conn.execute("UPDATE record_versions SET status='rework' WHERE record_id=? AND version=?",
                              (record_id, version))
            self.conn.execute("UPDATE records SET state=? WHERE record_id=?",
                              ("draft" if rec["current_version"] is None else "approved", record_id))
            self.conn.commit()
        else:
            self.conn.execute("UPDATE record_versions SET status='rejected' WHERE record_id=? AND version=?",
                              (record_id, version))
            self.conn.execute("UPDATE records SET state=? WHERE record_id=?",
                              ("draft" if rec["current_version"] is None else "approved", record_id))
            self.conn.commit()
        return decision

    def _after_expert_approval(self, reviewer_id, record_id, version):
        """Research version 1.0: the expert's approval publishes the version. Version 1.1 (kg.management)
        overrides this step to require the process owner's approval as well."""
        self._publish(reviewer_id, record_id, version)

    def publish(self, actor_id, record_id):
        """Explicit publication request: allowed only if the latest version has an approving review."""
        u = self.user(actor_id)
        rec = self.record_row(record_id)
        version = rec["latest_version"]
        ok = self.conn.execute(
            "SELECT 1 FROM reviews WHERE record_id=? AND version=? AND decision='approve'",
            (record_id, version)).fetchone()
        if not ok or not role_allows(u, "approve"):
            self._deny(actor_id, "publish", "record", record_id, "publication without completed review is blocked")
        self._publish(actor_id, record_id, version)

    def _publish(self, actor_id, record_id, version):
        rec = self.record_row(record_id)
        self.conn.execute("UPDATE record_versions SET status='superseded' WHERE record_id=? AND status='approved'",
                          (record_id,))
        self.conn.execute("UPDATE record_versions SET status='approved' WHERE record_id=? AND version=?",
                          (record_id, version))
        v = self._version(record_id, version)
        c = v["content"]
        cls = c.get("classification", {})
        self.conn.execute(
            "UPDATE records SET state='approved', current_version=?, title=?, department=?, project=?, "
            "equipment=?, technology=? WHERE record_id=?",
            (version, c.get("title", rec["title"]), cls.get("department"), cls.get("project"),
             db.dumps(cls.get("equipment", [])), db.dumps(cls.get("technology", [])), record_id))
        if rec["task_id"]:
            self.conn.execute("UPDATE documentation_tasks SET status='done' WHERE task_id=?", (rec["task_id"],))
        self._index(record_id, c)
        if not self.conn.execute("SELECT 1 FROM qr_tokens WHERE record_id=?", (record_id,)).fetchone():
            self.conn.execute("INSERT INTO qr_tokens(token,record_id,created_at) VALUES (?,?,?)",
                              (secrets.token_urlsafe(8), record_id, db.utcnow()))
        self.conn.commit()
        self.audit(actor_id, "publish", "record", record_id, details={"version": version})

    def _index(self, record_id, content):
        self.conn.execute("DELETE FROM search_fts WHERE record_id=?", (record_id,))
        cls = content.get("classification", {})
        meta = " ".join([cls.get("department") or "", cls.get("project") or "",
                         " ".join(cls.get("equipment", [])), " ".join(cls.get("technology", [])),
                         content.get("source", {}).get("author_name", "")])
        self.conn.execute("INSERT INTO search_fts(record_id,title,meta,body) VALUES (?,?,?,?)",
                          (record_id, content.get("title", ""), meta, card_text(content)))

    # ---------------------------------------------------------- access / read
    def can_view(self, user_id, record_id) -> bool:
        u = self.user(user_id)
        rec = self.record_row(record_id)
        if rec["current_version"] is None or rec["state"] == "archived":
            return False
        return can_view_approved(u, rec)

    def get_record(self, user_id, record_id) -> dict:
        """Current approved version, if the user may see it."""
        self._require(user_id, "view_approved", "record", record_id)
        rec = self.record_row(record_id)
        if rec["current_version"] is None:
            self._deny(user_id, "view_approved", "record", record_id, "no approved version (AI draft not visible before review)")
        if rec["state"] == "archived":
            self._deny(user_id, "view_approved", "record", record_id, "archived")
        if not can_view_approved(self.user(user_id), rec):
            self._deny(user_id, "view_approved", "record", record_id, f"access level {rec['access_level']}")
        v = self._version(record_id, rec["current_version"])
        author = self.user(rec["author_id"])
        self.audit(user_id, "view_approved", "record", record_id, details={"version": v["version"]})
        return {"record": rec, "version": v, "author_active": bool(author["active"]), "author_name": author["name"]}

    def visible_records(self, user_id, filters=None) -> list[dict]:
        u = self._require(user_id, "search", None, None)
        rows = [self.record_row(r["record_id"]) for r in
                self.conn.execute("SELECT record_id FROM records WHERE current_version IS NOT NULL AND state!='archived'")]
        out = [r for r in rows if can_view_approved(u, r)]
        return [r for r in out if match_filters(r, filters or {}, self)]

    def search(self, user_id, query, filters=None, k=10, log_gap_if_empty=True) -> list[dict]:
        """Keyword search (FTS5 BM25) over approved current versions visible to the user."""
        from .retrieval import fts_query
        u = self._require(user_id, "search", "query", None)
        q = fts_query(query, prefix_len=5)
        rows = []
        if q:
            try:
                rows = self.conn.execute(
                    "SELECT record_id, bm25(search_fts, 0, 3.0, 2.0, 1.0) AS s FROM search_fts "
                    "WHERE search_fts MATCH ? ORDER BY s LIMIT 200", (q,)).fetchall()
            except sqlite3.OperationalError:
                rows = []
        out = []
        for r in rows:
            rec = self.record_row(r["record_id"])
            if rec["current_version"] is None or rec["state"] == "archived":
                continue
            if not can_view_approved(u, rec) or not match_filters(rec, filters or {}, self):
                continue
            out.append({"record_id": rec["record_id"], "title": rec["title"], "score": -float(r["s"]),
                        "department": rec["department"], "author_id": rec["author_id"]})
            if len(out) >= k:
                break
        self.audit(user_id, "search", "query", None, details={"query": query, "filters": filters or {},
                                                              "results": [o["record_id"] for o in out]})
        if not out and log_gap_if_empty:
            self.log_gap("search_no_result", query, user_id=user_id)
        return out

    def history(self, user_id, record_id) -> list[dict]:
        u = self.user(user_id)
        rec = self.record_row(record_id)
        privileged = role_allows(u, "view_draft")
        if not privileged and not self.can_view(user_id, record_id):
            self._deny(user_id, "history", "record", record_id, "no access")
        out = []
        for r in self.conn.execute("SELECT version FROM record_versions WHERE record_id=? ORDER BY version", (record_id,)):
            v = self._version(record_id, r["version"])
            if not privileged and v["status"] not in ("approved", "superseded"):
                continue
            if not privileged and v["status"] == "superseded":
                # ordinary users see only versions that were approved at some point
                was = self.conn.execute("SELECT 1 FROM reviews WHERE record_id=? AND version=? AND decision='approve'",
                                        (record_id, v["version"])).fetchone()
                if not was:
                    continue
            out.append({k: v[k] for k in ("version", "status", "created_by", "created_at", "change_note",
                                          "ai_generated", "ai_fields")} | {"title": v["content"].get("title")})
        self.audit(user_id, "history", "record", record_id)
        return out

    def start_revision(self, actor_id, record_id, changes: dict, note) -> int:
        """New version of an approved record; the current approved version stays visible until re-approval."""
        self._require(actor_id, "start_revision", "record", record_id)
        rec = self.record_row(record_id)
        if rec["current_version"] is None:
            raise WorkflowError("record has no approved version")
        base = self._version(record_id, rec["current_version"])
        content = json.loads(json.dumps(base["content"]))
        content.update(changes)
        newv = rec["latest_version"] + 1
        ai_fields = [f for f in base["ai_fields"] if f not in changes]
        self.conn.execute(
            "INSERT INTO record_versions(record_id,version,content_json,ai_generated,ai_fields,flags_json,"
            "source_submission_id,created_by,created_at,change_note,status) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (record_id, newv, db.dumps(content), 1 if ai_fields else 0, db.dumps(ai_fields),
             db.dumps(base["flags"]), base["source_submission_id"], actor_id, db.utcnow(), note, "draft"))
        self.conn.execute("UPDATE records SET latest_version=?, state='revision' WHERE record_id=?", (newv, record_id))
        self.conn.commit()
        self.audit(actor_id, "start_revision", "record", record_id, details={"new_version": newv, "note": note})
        return newv

    def archive(self, actor_id, record_id):
        self._require(actor_id, "archive", "record", record_id)
        self.conn.execute("UPDATE records SET state='archived' WHERE record_id=?", (record_id,))
        self.conn.execute("DELETE FROM search_fts WHERE record_id=?", (record_id,))
        self.conn.commit()
        self.audit(actor_id, "archive", "record", record_id)

    # ------------------------------------------------------------------ QR
    def qr_token(self, record_id) -> str | None:
        r = self.conn.execute("SELECT token FROM qr_tokens WHERE record_id=?", (record_id,)).fetchone()
        return r["token"] if r else None

    def resolve_qr(self, user_id, token) -> dict:
        self._require(user_id, "resolve_qr", "qr", token)
        r = self.conn.execute("SELECT record_id FROM qr_tokens WHERE token=?", (token,)).fetchone()
        if r is None:
            self.audit(user_id, "resolve_qr", "qr", token, allowed=False, details={"reason": "unknown token"})
            raise WorkflowError("unknown QR token")
        out = self.get_record(user_id, r["record_id"])
        self.audit(user_id, "resolve_qr", "qr", token, details={"record": r["record_id"], "version": out["version"]["version"]})
        return out

    # --------------------------------------------------------- recommendations
    def add_recommendation(self, actor_id, text, basis_records, rationale="", generated_by="rule") -> str:
        self._require(actor_id, "generate_recommendations", "recommendation", None)
        valid = [r for r in basis_records if self._is_approved(r)]
        if not valid:
            raise WorkflowError("recommendation must be based on approved records")
        rec_id = self._new_id("REC")
        self.conn.execute(
            "INSERT INTO recommendations(rec_id,text,rationale,basis_records,status,generated_by,created_at) "
            "VALUES (?,?,?,?,?,?,?)",
            (rec_id, text, rationale, db.dumps(valid), "proposal", generated_by, db.utcnow()))
        self.conn.commit()
        self.audit(actor_id, "recommendation_proposed", "recommendation", rec_id,
                   details={"basis": valid, "dropped_basis": [r for r in basis_records if r not in valid]})
        return rec_id

    def _is_approved(self, record_id):
        r = self.conn.execute("SELECT current_version FROM records WHERE record_id=?", (record_id,)).fetchone()
        return bool(r and r["current_version"] is not None)

    def decide_recommendation(self, manager_id, rec_id, accept: bool, justification,
                              measure_text=None, owner_id=None, due_date=None) -> str | None:
        """Only a manager turns a recommendation into an improvement measure (or rejects it)."""
        self._require(manager_id, "decide_recommendation", "recommendation", rec_id)
        r = self.conn.execute("SELECT * FROM recommendations WHERE rec_id=?", (rec_id,)).fetchone()
        if r is None:
            raise WorkflowError("unknown recommendation")
        if r["status"] != "proposal":
            raise WorkflowError("already decided")
        if not (justification or "").strip():
            raise WorkflowError("justification required")
        status = "accepted" if accept else "rejected"
        self.conn.execute(
            "UPDATE recommendations SET status=?, decided_by=?, decided_at=?, justification=? WHERE rec_id=?",
            (status, manager_id, db.utcnow(), justification, rec_id))
        mid = None
        if accept:
            mid = self._new_id("MEAS")
            self.conn.execute(
                "INSERT INTO improvement_measures(measure_id,rec_id,text,owner_id,due_date,status,created_by,created_at) "
                "VALUES (?,?,?,?,?,?,?,?)",
                (mid, rec_id, measure_text or r["text"], owner_id, due_date, "planned", manager_id, db.utcnow()))
        self.conn.commit()
        self.audit(manager_id, "decide_recommendation", "recommendation", rec_id,
                   details={"status": status, "measure": mid})
        return mid

    def recommendations(self):
        out = []
        for r in self.conn.execute("SELECT * FROM recommendations ORDER BY created_at"):
            d = dict(r)
            d["basis_records"] = json.loads(d["basis_records"])
            out.append(d)
        return out

    def measures(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM improvement_measures ORDER BY created_at")]

    # ------------------------------------------------------------- gaps
    def log_gap(self, source, text, user_id=None, record_id=None):
        self.conn.execute("INSERT INTO knowledge_gaps(source,text,record_id,user_id,status,created_at) VALUES (?,?,?,?,?,?)",
                          (source, text, record_id, user_id, "open", db.utcnow()))
        self.conn.commit()

    def gaps(self):
        return [dict(r) for r in self.conn.execute("SELECT * FROM knowledge_gaps ORDER BY created_at DESC")]

    # ------------------------------------------------------------- dashboard
    def dashboard(self, user_id) -> dict:
        self._require(user_id, "view_dashboard", None, None)
        q = lambda sql, *a: [dict(r) for r in self.conn.execute(sql, a)]
        tasks = q("SELECT status, COUNT(*) n FROM documentation_tasks GROUP BY status")
        states = q("SELECT state, COUNT(*) n FROM records GROUP BY state")
        pending = q("SELECT record_id, title, department, state FROM records WHERE state IN ('review','revision') ORDER BY created_at")
        recs = q("SELECT status, COUNT(*) n FROM recommendations GROUP BY status")
        measures = q("SELECT status, COUNT(*) n FROM improvement_measures GROUP BY status")
        gaps = q("SELECT source, COUNT(*) n FROM knowledge_gaps WHERE status='open' GROUP BY source")
        open_missing = 0
        for r in self.conn.execute("SELECT record_id, current_version FROM records WHERE current_version IS NOT NULL"):
            v = self._version(r["record_id"], r["current_version"])
            open_missing += len(v["content"].get("missing_information") or [])
        inactive_authors = q("SELECT u.user_id, u.name, COUNT(r.record_id) n FROM users u JOIN records r "
                             "ON r.author_id=u.user_id WHERE u.active=0 AND r.current_version IS NOT NULL GROUP BY u.user_id")
        self.audit(user_id, "view_dashboard")
        return {"tasks": tasks, "record_states": states, "pending_reviews": pending, "recommendations": recs,
                "measures": measures, "gaps": gaps, "open_missing_information_items": open_missing,
                "records_of_inactive_authors": inactive_authors}

    def audit_log(self, user_id, limit=200):
        self._require(user_id, "view_audit")
        return [dict(r) for r in self.conn.execute("SELECT * FROM audit_log ORDER BY event_id DESC LIMIT ?", (limit,))]


def card_text(content: dict) -> str:
    """Plain text of a knowledge card used for search indexing and the assistant context."""
    parts = [content.get("title", ""), content.get("summary", "")]
    for key in ("facts", "actions", "outcomes", "recommendations"):
        parts.extend(content.get(key) or [])
    for c in content.get("causes") or []:
        parts.append(c.get("text", "") if isinstance(c, dict) else str(c))
    if content.get("verified_cause"):
        parts.append(content["verified_cause"])
    if content.get("raw_text"):
        parts.append(content["raw_text"])
    return "\n".join(p for p in parts if p)


def match_filters(rec: dict, filters: dict, kg=None) -> bool:
    for k, v in (filters or {}).items():
        if v in (None, "", []):
            continue
        if k in ("department", "project", "access_level"):
            if (rec.get(k) or "") != v:
                return False
        elif k in ("equipment", "technology"):
            vals = [x.lower() for x in rec.get(k) or []]
            want = [v] if isinstance(v, str) else list(v)
            if not all(any(w.lower() == x or w.lower() in x for x in vals) for w in want):
                return False
        elif k in ("author_id",):
            if rec.get("author_id") != v:
                return False
        elif k == "author_name" and kg is not None:
            if kg.user(rec["author_id"])["name"] != v:
                return False
    return True
