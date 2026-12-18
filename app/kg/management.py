# -*- coding: utf-8 -*-
"""Управлінський шар прототипу, версія 1.1 (не використовувався в експериментах A-F версії 1.0.0-research).

ManagedKnowledgeGuardian розширює KnowledgeGuardian:
- двоетапне затвердження за механізмом дисертації: фахова перевірка (фахівець з перевірки, перелік Д.6) і
  затвердження власником процесу (керівник підрозділу процесу); лише після обох рішень версія стає чинною;
- облік бізнес-процесів, критичних операційних знань і їх носіїв для показників дисертації: потреба в трансформації
  і здійсненність змін, вагомість, ризик утрати за незалежного вибуття і за верхньою межею Фреше, індекс
  критичності, портфель заходів збереження (розрахунки - kg.methodology, перевірені регресійними тестами);
- життєвий цикл операційного знання (9 етапів) і записи, що потребують перегляду.
Нові таблиці створюються командою CREATE TABLE IF NOT EXISTS і не змінюють таблиць версії 1.0.
Значення процесів і знань у демонстраційних базах - ілюстративні (тип "І") або сценарні (тип "П").
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import db
from .methodology import scenarios as S
from .roles import PermissionDenied
from .workflow import KnowledgeGuardian, WorkflowError

VERSION = "1.1.0"   # локальний кандидат; не опубліковано

SCHEMA_V11 = r"""
CREATE TABLE IF NOT EXISTS kg_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS business_processes (
    process_id   TEXT PRIMARY KEY,
    name         TEXT NOT NULL,
    department   TEXT,
    owner_id     TEXT REFERENCES users(user_id),
    need_scores  TEXT NOT NULL,          -- JSON {N1..N5: 1..5}
    feas_scores  TEXT NOT NULL,          -- JSON {F1..F4: 1..5}
    safety       INTEGER NOT NULL DEFAULT 0,
    data_kind    TEXT NOT NULL DEFAULT 'І',
    created_at   TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS critical_knowledge (
    knowledge_id    TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    process_id      TEXT REFERENCES business_processes(process_id),
    department      TEXT,
    equipment       TEXT NOT NULL DEFAULT '[]',
    consequence     INTEGER NOT NULL CHECK (consequence BETWEEN 1 AND 5),
    restore_time    INTEGER NOT NULL CHECK (restore_time BETWEEN 1 AND 5),
    tacitness       INTEGER NOT NULL CHECK (tacitness BETWEEN 1 AND 5),
    coverage        REAL NOT NULL CHECK (coverage BETWEEN 0 AND 1),
    access          REAL NOT NULL CHECK (access BETWEEN 0 AND 1),
    coverage_target REAL CHECK (coverage_target BETWEEN 0 AND 1),
    access_target   REAL CHECK (access_target BETWEEN 0 AND 1),
    safety          INTEGER NOT NULL DEFAULT 0,
    measure_text    TEXT,
    measure_hours   REAL,
    record_ids      TEXT NOT NULL DEFAULT '[]',
    data_kind       TEXT NOT NULL DEFAULT 'І',
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS knowledge_holders (
    knowledge_id TEXT NOT NULL REFERENCES critical_knowledge(knowledge_id),
    holder_name  TEXT NOT NULL,
    holder_id    TEXT REFERENCES users(user_id),
    departure_q  REAL NOT NULL CHECK (departure_q BETWEEN 0 AND 1),   -- сценарна річна ймовірність (П)
    PRIMARY KEY (knowledge_id, holder_name)
);

CREATE TABLE IF NOT EXISTS owner_approvals (
    approval_id INTEGER PRIMARY KEY AUTOINCREMENT,
    record_id   TEXT NOT NULL,
    version     INTEGER NOT NULL,
    owner_id    TEXT NOT NULL REFERENCES users(user_id),
    decision    TEXT NOT NULL CHECK (decision IN ('approve','return')),
    comment     TEXT,
    decided_at  TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS owner_approvals_append_only_u
BEFORE UPDATE ON owner_approvals BEGIN SELECT RAISE(ABORT, 'owner_approvals is append-only'); END;
CREATE TRIGGER IF NOT EXISTS owner_approvals_append_only_d
BEFORE DELETE ON owner_approvals BEGIN SELECT RAISE(ABORT, 'owner_approvals is append-only'); END;
"""

LIFECYCLE = [
    (1, "Визначення критичного знання"), (2, "Подія або доручення"), (3, "Фіксація досвіду"),
    (4, "Структурування проєкту засобами ШІ"), (5, "Фахова перевірка"), (6, "Затвердження власником процесу"),
    (7, "Збереження і доступ"), (8, "Застосування в роботі і навчанні"), (9, "Перегляд, вдосконалення, вилучення"),
]
DATA_KIND_UK = {"І": "ілюстративне значення", "П": "сценарне припущення", "Е": "оцінка експерта",
                "Ф": "фактичне значення"}


def _now():
    return datetime.now(timezone.utc)


class ManagedKnowledgeGuardian(KnowledgeGuardian):
    """KnowledgeGuardian з двоетапним затвердженням і управлінськими показниками (версія 1.1)."""

    def __init__(self, db_path, review_months: int = 12):
        super().__init__(db_path)
        self.conn.executescript(SCHEMA_V11)
        self.conn.execute("INSERT OR REPLACE INTO kg_meta(key,value) VALUES ('app_version',?)", (VERSION,))
        self.conn.execute("INSERT OR IGNORE INTO kg_meta(key,value) VALUES ('approval_mode','expert_and_owner')")
        self.conn.commit()
        self.review_months = review_months

    # ------------------------------------------------------------------ ідентичність, чинність запису
    def _require(self, actor_id, action, object_type=None, object_id=None) -> dict:
        """Як у версії 1.0, але невідома ідентичність теж записується в журнал як відмова (PermissionDenied)."""
        try:
            self.user(actor_id)
        except WorkflowError:
            self.audit(actor_id, action, object_type, object_id, allowed=False, details={"reason": "unknown user"})
            raise PermissionDenied(f"{action} denied for {actor_id}: unknown user")
        return super()._require(actor_id, action, object_type, object_id)

    def _record_or_deny(self, actor_id, action, record_id) -> dict:
        try:
            return self.record_row(record_id)
        except WorkflowError:
            self.audit(actor_id, action, "record", record_id, allowed=False, details={"reason": "unknown record"})
            raise

    @staticmethod
    def operational(rec) -> bool:
        """Запис чинний для роботи: є затверджена версія і запис не архівовано. Під час перегляду нової версії
        (стани revision, review) попередня затверджена версія лишається чинною."""
        return bool(rec) and rec["current_version"] is not None and rec["state"] != "archived"

    def _is_approved(self, record_id):
        try:
            return self.operational(self.record_row(record_id))
        except WorkflowError:
            return False

    # ------------------------------------------------------------------ двоетапне затвердження
    def _after_expert_approval(self, reviewer_id, record_id, version):
        """Схвалення фахівцем не публікує версію: вона чекає на рішення власника процесу."""
        rec = self.record_row(record_id)
        self.conn.execute("UPDATE records SET state='review' WHERE record_id=?", (record_id,))
        self.conn.execute("UPDATE record_versions SET status='in_review' WHERE record_id=? AND version=?",
                          (record_id, version))
        if rec["task_id"]:
            self.conn.execute("UPDATE documentation_tasks SET status='in_review' WHERE task_id=?", (rec["task_id"],))
        self.conn.commit()
        self.audit(reviewer_id, "expert_verified", "record", record_id,
                   details={"version": version, "next": "process_owner_approval"})

    def expert_verified(self, record_id, version) -> bool:
        return self.conn.execute("SELECT 1 FROM reviews WHERE record_id=? AND version=? AND decision='approve'",
                                 (record_id, version)).fetchone() is not None

    def owner_decision(self, record_id, version):
        r = self.conn.execute("SELECT * FROM owner_approvals WHERE record_id=? AND version=? ORDER BY approval_id DESC",
                              (record_id, version)).fetchone()
        return dict(r) if r else None

    def is_process_owner(self, user_id, record_id) -> bool:
        try:
            u = self.user(user_id)
            rec = self.record_row(record_id)
        except WorkflowError:
            return False
        if not u or not u["active"] or u["role"] != "manager":
            return False
        owners = {r["owner_id"] for r in self.conn.execute(
            "SELECT owner_id FROM business_processes WHERE name=? OR process_id=?", (rec["project"] or "", rec["project"] or ""))}
        if owners:
            return user_id in owners
        return (u.get("department") or "") == (rec["department"] or "")

    def owner_queue(self, user_id) -> list[dict]:
        """Записи, які фахівець уже перевірив і які чекають рішення цього власника процесу."""
        out = []
        for r in self.conn.execute("SELECT record_id FROM records WHERE state='review'"):
            rec = self.record_row(r["record_id"])
            v = rec["latest_version"]
            if self.expert_verified(rec["record_id"], v) and self.owner_decision(rec["record_id"], v) is None \
                    and self.is_process_owner(user_id, rec["record_id"]):
                out.append(rec)
        return out

    def owner_approve(self, owner_id, record_id, approve: bool, comment="") -> str:
        try:
            u = self.user(owner_id)
        except WorkflowError:
            self.audit(owner_id, "owner_approve", "record", record_id, allowed=False, details={"reason": "unknown user"})
            raise PermissionDenied(f"owner_approve denied for {owner_id}: unknown user")
        rec = self._record_or_deny(owner_id, "owner_approve", record_id)
        version = rec["latest_version"]
        if not self.is_process_owner(owner_id, record_id):
            self._deny(owner_id, "owner_approve", "record", record_id, "only the process owner may approve")
        if rec["author_id"] == owner_id:
            self._deny(owner_id, "owner_approve", "record", record_id, "author cannot approve own record")
        if rec["state"] != "review" or not self.expert_verified(record_id, version):
            self._deny(owner_id, "owner_approve", "record", record_id, "expert review of the latest version is missing")
        if self.owner_decision(record_id, version) is not None:
            raise WorkflowError("decision already recorded for this version")
        decision = "approve" if approve else "return"
        self.conn.execute("INSERT INTO owner_approvals(record_id,version,owner_id,decision,comment,decided_at) "
                          "VALUES (?,?,?,?,?,?)", (record_id, version, owner_id, decision, comment, db.utcnow()))
        self.conn.commit()
        self.audit(owner_id, "owner_approve", "record", record_id, details={"version": version, "decision": decision,
                                                                             "role": u["role"]})
        if approve:
            self._publish(owner_id, record_id, version)
        else:
            self.conn.execute("UPDATE record_versions SET status='rework' WHERE record_id=? AND version=?",
                              (record_id, version))
            self.conn.execute("UPDATE records SET state=? WHERE record_id=?",
                              ("draft" if rec["current_version"] is None else "approved", record_id))
            self.conn.commit()
        return decision

    def _publish(self, actor_id, record_id, version):
        super()._publish(actor_id, record_id, version)
        self._link_from_task(record_id)

    def _link_from_task(self, record_id):
        """Доручення з позначкою [K-...] пов’язує затверджений запис із критичним знанням (джерело простежується)."""
        import re
        rec = self.record_row(record_id)
        if not rec["task_id"]:
            return
        t = self.conn.execute("SELECT title, description FROM documentation_tasks WHERE task_id=?", (rec["task_id"],)).fetchone()
        for kid in re.findall(r"\[(K-[A-Za-z0-9-]+)\]", f"{t['title']} {t['description'] or ''}"):
            if self.conn.execute("SELECT 1 FROM critical_knowledge WHERE knowledge_id=?", (kid,)).fetchone():
                self.link_record(kid, record_id)

    def publish(self, actor_id, record_id):
        """Окремий запит на публікацію. У версії 1.1 запис публікує рішення власника процесу (owner_approve), тому
        тут дозволено лише чинному власнику процесу для неархівованого запису, остання версія якого пройшла фахову
        перевірку і затверджена ним, але ще не стала чинною. Повторна публікація чинної версії і повернення
        архівованого запису заборонені: вони не оновлюють строку перегляду і не створюють подій publish."""
        try:   # окремої ролі "publish" немає: право має лише чинний власник процесу (перевірка нижче)
            u = self.user(actor_id)
        except WorkflowError:
            self.audit(actor_id, "publish", "record", record_id, allowed=False, details={"reason": "unknown user"})
            raise PermissionDenied(f"publish denied for {actor_id}: unknown user")
        if not u["active"]:
            self._deny(actor_id, "publish", "record", record_id, "user deactivated")
        rec = self._record_or_deny(actor_id, "publish", record_id)
        v = rec["latest_version"]
        if rec["state"] == "archived":
            self._deny(actor_id, "publish", "record", record_id, "archived record cannot be republished")
        if not self.is_process_owner(actor_id, record_id):
            self._deny(actor_id, "publish", "record", record_id, "only the process owner may publish")
        if rec["current_version"] == v:
            self._deny(actor_id, "publish", "record", record_id, "version already current; repeated publication blocked")
        od = self.owner_decision(record_id, v)
        if not self.expert_verified(record_id, v) or not od or od["decision"] != "approve":
            self._deny(actor_id, "publish", "record", record_id,
                       "publication requires expert review and process owner approval")
        self._publish(actor_id, record_id, v)

    # ------------------------------------------------------------------ інші точки зміни стану запису
    def _deny_if_archived(self, actor_id, action, rec):
        if rec["state"] == "archived":
            self._deny(actor_id, action, "record", rec["record_id"], "archived record cannot return to operational use")

    def send_to_review(self, actor_id, record_id):
        self._require(actor_id, "send_to_review", "record", record_id)
        self._deny_if_archived(actor_id, "send_to_review", self._record_or_deny(actor_id, "send_to_review", record_id))
        return super().send_to_review(actor_id, record_id)

    def edit_draft(self, actor_id, record_id, changes: dict, note="Редагування фахівцем з перевірки") -> int:
        self._require(actor_id, "edit_draft", "record", record_id)
        self._deny_if_archived(actor_id, "edit_draft", self._record_or_deny(actor_id, "edit_draft", record_id))
        return super().edit_draft(actor_id, record_id, changes, note)

    def start_revision(self, actor_id, record_id, changes: dict, note) -> int:
        """Нова версія чинного запису: лише для неархівованого запису і лише тим, хто бачить його чинну версію
        (працівник), або фахівцем з перевірки чи координатором."""
        u = self._require(actor_id, "start_revision", "record", record_id)
        rec = self._record_or_deny(actor_id, "start_revision", record_id)
        self._deny_if_archived(actor_id, "start_revision", rec)
        if u["role"] == "employee" and not self.can_view(actor_id, record_id):
            self._deny(actor_id, "start_revision", "record", record_id, "no access to the approved version")
        return super().start_revision(actor_id, record_id, changes, note)

    def archive(self, actor_id, record_id):
        self._require(actor_id, "archive", "record", record_id)
        rec = self._record_or_deny(actor_id, "archive", record_id)
        if rec["state"] == "archived":
            raise WorkflowError("record already archived")
        return super().archive(actor_id, record_id)

    def review(self, reviewer_id, record_id, checklist: dict, comment="", verified_cause=None, safety=None) -> str:
        self._require(reviewer_id, "review", "record", record_id)
        rec = self._record_or_deny(reviewer_id, "review", record_id)
        if rec["state"] == "review" and self.expert_verified(record_id, rec["latest_version"]):
            self._deny(reviewer_id, "review", "record", record_id, "version already verified; waiting for the process owner")
        return super().review(reviewer_id, record_id, checklist, comment, verified_cause, safety)

    def dashboard(self, user_id) -> dict:
        """Як у версії 1.0, але відкриті відомості і записи неактивних авторів - лише для чинних записів."""
        d = super().dashboard(user_id)
        rows = [self.record_row(r["record_id"]) for r in
                self.conn.execute("SELECT record_id FROM records WHERE current_version IS NOT NULL")]
        live = [r for r in rows if self.operational(r)]
        d["open_missing_information_items"] = sum(
            len(self._version(r["record_id"], r["current_version"])["content"].get("missing_information") or [])
            for r in live)
        inactive = {}
        for r in live:
            a = self.user(r["author_id"])
            if not a["active"]:
                inactive.setdefault(a["user_id"], {"user_id": a["user_id"], "name": a["name"], "n": 0})["n"] += 1
        d["records_of_inactive_authors"] = list(inactive.values())
        return d

    # ------------------------------------------------------------------ життєвий цикл
    def published_at(self, record_id):
        r = self.conn.execute("SELECT ts FROM audit_log WHERE action='publish' AND object_id=? ORDER BY event_id DESC",
                              (record_id,)).fetchone()
        return r["ts"] if r else None

    def lifecycle(self, record_id) -> dict:
        rec = self.record_row(record_id)
        v = rec["latest_version"]
        uses = self.conn.execute("SELECT COUNT(*) n FROM audit_log WHERE action='view_approved' AND object_id=? "
                                 "AND actor_id!=?", (record_id, rec["author_id"])).fetchone()["n"]
        due = None
        pub = self.published_at(record_id)
        if pub:
            due = datetime.fromisoformat(pub.replace("Z", "+00:00")) + timedelta(days=round(30.44 * self.review_months))
        if rec["state"] == "archived":
            stage = 9
        elif rec["state"] == "review" and self.expert_verified(record_id, v):
            stage = 6
        elif rec["state"] in ("review", "revision"):
            stage = 5
        elif rec["current_version"] is None:
            stage = 4
        elif due and due < _now():
            stage = 9
        else:
            stage = 8 if uses else 7
        return {"record_id": record_id, "stage": stage, "stage_label": dict(LIFECYCLE)[stage], "uses": uses,
                "published_at": pub, "review_due": due.date().isoformat() if due else None,
                "review_overdue": bool(due and due < _now())}

    def overdue_reviews(self) -> list[dict]:
        out = []
        for r in self.conn.execute("SELECT record_id FROM records WHERE current_version IS NOT NULL AND state='approved'"):
            lc = self.lifecycle(r["record_id"])
            if lc["review_overdue"]:
                out.append({**self.record_row(r["record_id"]), **lc})
        return out

    # ------------------------------------------------------------------ процеси і критичні знання
    def add_process(self, process_id, name, department, owner_id, need, feas, safety=False, data_kind="І"):
        self.conn.execute("INSERT OR REPLACE INTO business_processes VALUES (?,?,?,?,?,?,?,?,?)",
                          (process_id, name, department, owner_id, db.dumps(need), db.dumps(feas), int(safety),
                           data_kind, db.utcnow()))
        self.conn.commit()

    def add_knowledge(self, knowledge_id, title, process_id, department, scores, coverage, access, holders,
                      coverage_target=None, access_target=None, safety=False, measure_text=None, measure_hours=None,
                      equipment=(), record_ids=(), data_kind="І"):
        validate_knowledge(scores, coverage, access, coverage_target, access_target, holders, measure_hours)
        c, r, t = scores
        self.conn.execute("INSERT OR REPLACE INTO critical_knowledge VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                          (knowledge_id, title, process_id, department, db.dumps(list(equipment)), c, r, t, coverage,
                           access, coverage_target, access_target, int(safety), measure_text, measure_hours,
                           db.dumps(list(record_ids)), data_kind, db.utcnow()))
        self.conn.execute("DELETE FROM knowledge_holders WHERE knowledge_id=?", (knowledge_id,))
        for h in holders:
            self.conn.execute("INSERT INTO knowledge_holders(knowledge_id,holder_name,holder_id,departure_q) VALUES (?,?,?,?)",
                              (knowledge_id, h["name"], h.get("user_id"), h["q"]))
        self.conn.commit()

    def link_record(self, knowledge_id, record_id):
        row = self.conn.execute("SELECT record_ids FROM critical_knowledge WHERE knowledge_id=?", (knowledge_id,)).fetchone()
        ids = db.loads(row["record_ids"], [])
        if record_id not in ids:
            ids.append(record_id)
            self.conn.execute("UPDATE critical_knowledge SET record_ids=? WHERE knowledge_id=?", (db.dumps(ids), knowledge_id))
            self.conn.commit()

    def processes(self, user_id) -> list[dict]:
        self._require(user_id, "view_dashboard")
        rows = [dict(r) for r in self.conn.execute("SELECT * FROM business_processes ORDER BY process_id")]
        if not rows:
            return []
        procs = {r["name"]: {"need": db.loads(r["need_scores"]), "feas": db.loads(r["feas_scores"]),
                             "safety": bool(r["safety"])} for r in rows}
        calc = {c["process"]: c for c in S.process_priorities(procs)}
        for r in rows:
            r.update({k: calc[r["name"]][k] for k in ("need", "feas", "quadrant")})
            r["owner_name"] = (self.user(r["owner_id"]) or {}).get("name") if r["owner_id"] else None
        return rows

    def knowledge_inventory(self, user_id, assume_targets=False) -> list[dict]:
        """Критичні знання з показниками дисертації. Носії з деактивованим обліковим записом не враховуються:
        якщо активних носіїв не лишилося, знання стає наявним дефіцитом.

        Затвердження запису не змінює показників ризику: зафіксована частка c і доступність a беруться лише з
        оцінки, яку вносить керівник (поля coverage, access); прапорець verified означає наявність чинного
        пов’язаного запису, а не кількісне зниження ризику. Імовірність спільної події дорівнює сценарному
        значенню COMMON, але не більша за найменшу q носія (умова допустимості моделі: pi <= min q)."""
        self._require(user_id, "view_dashboard")
        out = []
        for r in [dict(x) for x in self.conn.execute("SELECT * FROM critical_knowledge ORDER BY knowledge_id")]:
            holders = [dict(h) for h in self.conn.execute("SELECT * FROM knowledge_holders WHERE knowledge_id=?",
                                                          (r["knowledge_id"],))]
            active = []
            for h in holders:
                u = self.user(h["holder_id"]) if h["holder_id"] else None
                h["active"] = bool(u["active"]) if u else True
                if h["active"]:
                    active.append(h)
            # ціль заходу задано повністю лише тоді, коли відомі обидві цільові величини; інакше ефект заходу не
            # припускається (ціль = поточний стан для обох величин), а захід не бере участі в оптимізації портфеля
            ct0, at0 = r["coverage_target"], r["access_target"]
            target_missing = ct0 is None or at0 is None
            target_status = ("complete" if not target_missing else
                             "missing" if ct0 is None and at0 is None else "partial")
            ct, at = (ct0, at0) if not target_missing else (r["coverage"], r["access"])
            target_below = not target_missing and (ct0 < r["coverage"] or at0 < r["access"])
            qs = [h["departure_q"] for h in active]
            common = min(S.COMMON, min(qs)) if qs else S.COMMON
            calc = S.knowledge_row(r["title"], (r["consequence"], r["restore_time"], r["tacitness"]),
                                   qs, r["coverage"], r["access"], ct, at, bool(r["safety"]), common)
            recs = []
            for rid in db.loads(r["record_ids"], []):
                try:
                    rec = self.record_row(rid)
                except WorkflowError:
                    rec = None
                if rec:
                    recs.append({"record_id": rid, "state": rec["state"], "approved": self.operational(rec)})
            r.update({"holders": holders, "active_holders": len(active), "calc": calc, "records": recs,
                      "target_missing": target_missing, "target_status": target_status, "target_below": target_below,
                      "verified": any(x["approved"] for x in recs)})
            out.append(r)
        return out

    def preservation_portfolio(self, user_id, budget_hours) -> dict:
        """Портфель заходів збереження у межах фонду робочого часу (формула (5) статті 2). Знання без активного
        носія до портфеля не входить: для нього потрібне відновлення компетенції окремим рішенням керівника."""
        inv = self.knowledge_inventory(user_id)
        return portfolio_from_inventory(inv, budget_hours)

    def management_summary(self, user_id) -> dict:
        inv = self.knowledge_inventory(user_id)
        holders = {}
        for k in inv:
            for h in k["holders"]:
                if h["active"]:
                    holders.setdefault(h["holder_name"], []).append(k["knowledge_id"])
        return {
            "knowledge_total": len(inv),
            "single_holder": sum(1 for k in inv if k["active_holders"] == 1),
            "deficits": sum(1 for k in inv if k["active_holders"] == 0),
            "verified": sum(1 for k in inv if k["verified"]),
            "max_criticality_upper": max([k["calc"]["IKZ0_hi"] for k in inv if not k["calc"]["deficit"]] or [0.0]),
            "holder_concentration": sorted(((n, len(v)) for n, v in holders.items()), key=lambda x: -x[1]),
            "owner_pending": self.conn.execute(
                "SELECT COUNT(*) n FROM records r WHERE r.state='review' AND EXISTS (SELECT 1 FROM reviews v WHERE "
                "v.record_id=r.record_id AND v.version=r.latest_version AND v.decision='approve')").fetchone()["n"],
            "overdue_reviews": len(self.overdue_reviews()),
            "data_kinds": sorted({k["data_kind"] for k in inv}),
        }


def _share(name, x, optional=False):
    if x is None and optional:
        return
    if isinstance(x, bool) or not isinstance(x, (int, float)) or not (0 <= x <= 1):
        raise ValueError(f"{name} має бути часткою в межах [0; 1]")


def validate_knowledge(scores, coverage, access, coverage_target, access_target, holders, measure_hours):
    """Перевірка вхідних даних до запису в базу (контрольована помилка замість порушення обмежень SQLite)."""
    if len(scores) != 3 or any(isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 5 for v in scores):
        raise ValueError("бали наслідків, часу відновлення і неявності мають бути цілими 1-5")
    _share("зафіксована частка c", coverage)
    _share("доступність a", access)
    _share("цільова зафіксована частка", coverage_target, True)
    _share("цільова доступність", access_target, True)
    for h in holders:
        _share(f"імовірність вибуття носія {h.get('name')}", h.get("q"))
    if measure_hours is not None and (isinstance(measure_hours, bool) or not isinstance(measure_hours, (int, float))
                                      or measure_hours < 0):
        raise ValueError("потрібний час заходу має бути невід’ємним числом годин")


def portfolio_from_inventory(inv, budget_hours) -> dict:
    """Портфель заходів збереження (формула (5) статті 2) лише із заходів з повними даними. Захід не бере участі в
    оптимізації, якщо не задано потрібний час, ціль задано не повністю або ціль нижча за поточний стан. Якщо такий
    неповний захід стосується знання, пов’язаного з безпекою, портфель не формується (blocked): обов’язковий захід
    не можна ні пропустити, ні оцінити."""
    live = [k for k in inv if not k["calc"]["deficit"]]
    incomplete, eligible = [], []
    for k in live:
        why = []
        if k.get("measure_hours") is None or k["measure_hours"] <= 0:
            why.append("не задано потрібний час заходу")
        if k.get("target_missing"):
            why.append("ціль задано не повністю" if k.get("target_status") == "partial" else "ціль не задано")
        if k.get("target_below"):
            why.append("ціль нижча за поточний стан")
        (incomplete if why else eligible).append(dict(k, incomplete_reasons=why) if why else k)
    blocked = [k for k in incomplete if k["safety"]]
    hours = {i: k["measure_hours"] for i, k in enumerate(eligible, 1)}
    effects = {i: k["calc"]["V"] * (k["calc"]["e1"] - k["calc"]["e0"]) * min(k["calc"]["qs"])
               for i, k in enumerate(eligible, 1)}
    mandatory = {i for i, k in enumerate(eligible, 1) if k["safety"]}
    best = None if blocked else S.best_portfolio(budget_hours, hours, effects, mandatory)
    return {"eligible": eligible, "best": best, "selected": [eligible[i - 1] for i in (best or {}).get("selected", [])],
            "deficits": [k for k in inv if k["calc"]["deficit"]], "mandatory": [eligible[i - 1] for i in mandatory],
            "incomplete": incomplete, "blocked_mandatory": blocked}


def seed_reference_enterprise_b(kg: ManagedKnowledgeGuardian, owner_by_dept: dict, holders: dict, department: str):
    """Заповнює процеси Б1-Б6 і знання З1-З6 умовного підприємства Б ілюстративними значеннями розділу 3 дисертації.
    holders: {індекс знання 1..6: [(ім’я, user_id або None)]} - імена носіїв синтетичні; імовірності q - сценарні."""
    for i, (name, v) in enumerate(S.PROCESSES["B"].items(), 1):
        kg.add_process(f"P-B{i}", name, department, owner_by_dept.get(department), v["need"], v["feas"], v["safety"], "І")
    proc_of = {1: "P-B1", 2: "P-B4", 3: "P-B2", 4: "P-B3", 5: "P-B5", 6: "P-B1"}
    eq = {1: ["Верстат з ЧПК"], 2: ["Гідравлічний прес"], 3: ["Зварювальний пост"], 4: ["Координатно-вимірювальна машина"],
          5: ["Верстат з ЧПК"], 6: ["Застарілий токарний верстат"]}
    hours = S.PORTFOLIO_HOURS
    measures = {1: "Зафіксувати режими різання у верифікованій карті", 2: "Записати досвід діагностики гідравліки, "
                "картку біля преса з QR-кодом", 3: "Обов’язкова процедура зварювання з перевіркою", 4: "Інструкція "
                "вимірювання з відео", 5: "Бібліотека перевірених керуючих програм", 6: "Відновлення компетенції: "
                "навчання за документацією виробника і наставництво"}
    for i, (name, scores, qs, c0, a0, c1, a1, safety, _lk) in enumerate(S.KOBJ, 1):
        hl = holders.get(i, [])
        assert len(hl) == len(qs), (i, hl, qs)
        kg.add_knowledge(f"K-B{i}", name.split(" ", 1)[1], proc_of[i], department, scores, c0, a0,
                         [{"name": n, "user_id": uid, "q": q} for (n, uid), q in zip(hl, qs)], c1, a1, safety,
                         measures[i], hours.get(i), eq[i], data_kind="І")
