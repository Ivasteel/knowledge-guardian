"""Knowledge Guardian: Streamlit UI of the local research prototype (Ukrainian, mobile-friendly).

Five principal areas: "Записати досвід", "Додати відео", "База знань", "Запитати ШІ",
"Кабінет керівника" (with review, AI drafts, tasks, recommendations, continuity, audit).

Environment:
  KG_DB           SQLite database (default: copy of the latest eval run state)
  KG_RUN_DIR      run directory with recorded assistant answers (evaluation state)
  KG_LIVE_MODELS  1 = load the local models in the app (whisper medium, Qwen2.5-7B via mlx-lm, e5)
  KG_DEMO         1 = demonstration database banner
  KG_MEDIA_DIR    where uploads and generated media are stored (default: next to the database)
All permissions are enforced in the core package kg; the UI only calls it. Research users
are simulated roles chosen in the profile area; there is no authentication.
"""
from __future__ import annotations

import html
import json
import os
import sys
import uuid
from pathlib import Path
from urllib.parse import urlencode

import streamlit as st

APP = Path(__file__).resolve().parent
sys.path.insert(0, str(APP))

import kg_ui_helpers as H  # noqa: E402
from kg import qr as kgqr  # noqa: E402
from kg.config import portable_derived, resolve_path  # noqa: E402
from kg.roles import ACTION_ROLES, ROLE_LABELS_UK, PermissionDenied  # noqa: E402
from kg.safety import WARNING_UK, mark_commands  # noqa: E402
from kg.workflow import CHECKLIST, STATE_LABELS_UK, KnowledgeGuardian, WorkflowError  # noqa: E402
from kg import maintenance as MT  # noqa: E402
from kg.management import LIFECYCLE, VERSION, ManagedKnowledgeGuardian  # noqa: E402
import kg_analytics_ui as AN  # noqa: E402

KG_ROOT = APP.parent
TASK_STATUS_UK = {"assigned": "доручено", "submitted": "подано", "in_review": "на перевірці", "done": "виконано",
                  "cancelled": "скасовано"}
KIND_UK = {"incident": "практичний випадок", "instruction": "інструкція", "lesson": "урок"}
GAP_UK = {"assistant_abstention": "відмова помічника", "search_no_result": "пошук без результату",
          "missing_information": "відсутні відомості"}


def latest_run_dir():
    runs = sorted([p for p in (KG_ROOT / "results").glob("run_*") if (p / "app_state" / "kg.sqlite").exists()])
    return runs[-1] if runs else None


RUN_DIR = Path(os.environ["KG_RUN_DIR"]) if os.environ.get("KG_RUN_DIR") else latest_run_dir()
DB = os.environ.get("KG_DB") or (str(RUN_DIR / "app_state" / "kg_ui_copy.sqlite") if RUN_DIR else str(KG_ROOT / "demo" / "kg_demo.sqlite"))
LIVE = os.environ.get("KG_LIVE_MODELS") == "1"
DEMO = os.environ.get("KG_DEMO") == "1"
MEDIA_DIR = Path(os.environ.get("KG_MEDIA_DIR") or (Path(DB).parent / "media_uploads"))
MANAGED = os.environ.get("KG_APPROVAL_MODE") == "owner"      # версія 1.1: фахівець і власник процесу
DEFENCE = os.environ.get("KG_DEFENCE") == "1"
DEFENCE_ASSETS = KG_ROOT / "demo" / "defence_assets"
DECISION_UK = {"approve": "схвалено", "rework": "на доопрацювання", "reject": "відхилено", "return": "повернуто"}

st.set_page_config(page_title="Knowledge Guardian", layout="wide", initial_sidebar_state="collapsed")

import kg_style as UI  # noqa: E402

icon = UI.icon
st.markdown(UI.CSS + UI.TABLE_CSS, unsafe_allow_html=True)


@st.cache_resource
def get_kg(path):
    return ManagedKnowledgeGuardian(path) if MANAGED else KnowledgeGuardian(path)


@st.cache_resource
def get_params():
    from kg import config as kgconfig
    return kgconfig.frozen_params()


@st.cache_resource
def get_llm():
    from kg import config as kgconfig
    from kg.llm import LocalLLM
    c = kgconfig.settings()["llm"]
    return LocalLLM(kgconfig.hf_snapshot_path(c["repo_id"], c["revision"]), c["repo_id"], c["revision"],
                    log_path=Path(DB).parent / "app_llm_calls.jsonl")


@st.cache_resource
def get_asr():
    from kg.media import Transcriber
    return Transcriber("medium")


@st.cache_resource
def get_embedder():
    from kg import config as kgconfig
    from kg.embeddings import Embedder
    c = kgconfig.settings()["embeddings"]
    return Embedder(kgconfig.hf_snapshot_path(c["repo_id"], c["revision"]), c["repo_id"], c["revision"])


kg = get_kg(DB)

AREAS = {"home": "Головна", "record": "Фіксація досвіду", "video": "Інструкція з відео", "kb": "База знань",
         "ask": "Запитати ШІ", "manager": "Кабінет керівника", "profile": "Профіль", "mytasks": "Мої завдання",
         "analytics": "Управлінська аналітика", "demo": "Демонстрація для захисту"}
SUBTITLES = {
    "record": "Розкажіть про нетипову ситуацію голосом або текстом. ШІ підготує проєкт картки, який стане доступним "
              "лише після фахової перевірки" + (" і затвердження власником процесу." if MANAGED else "."),
    "video": "Відео роботи зі смартфона перетворюється на проєкт інструкції: етапи, ключові кадри, контрольний перелік.",
    "kb": "Затверджені знання: пошук, картки з джерелом, історія версій і QR-коди робочих місць.",
    "ask": "Відповіді лише на підставі затверджених знань, з посиланнями на записи.",
    "manager": "Доручення, фахова перевірка, затвердження і контроль механізму управління знаннями.",
    "analytics": "Критичні знання, ризик утрати, пріоритетні процеси, результативність трансформації та економічна "
                 "оцінка за методикою розділу 3 дисертації.",
    "profile": "Оберіть змодельовану роль. Це не автентифікація: роль задається для дослідження і демонстрації.",
    "mytasks": "Доручення керівника зафіксувати досвід.",
    "demo": "Сценарій на 2-3 хвилини: збереження критичного знання, організаційно-управлінський механізм, оцінка "
            "результативності та економічної доцільності.",
}
MANAGER_TABS = {"dashboard": "Панель", "tasks": "Доручення", "review": "Фахова перевірка", "draft": "Проєкти ШІ"}
if MANAGED:
    MANAGER_TABS.update({"approval": "Затвердження власником"})
MANAGER_TABS.update({"recs": "Рекомендації"})
# службові розділи винесено з основного ряду вкладок (функціональність збережено, доступ - за посиланням нижче)
SERVICE_TABS = ({"lifecycle": "Життєвий цикл"} if MANAGED else {})
SERVICE_TABS.update({"continuity": "Безперервність", "audit": "Журнал", "backup": "Резервна копія"})
KB_TABS = {"search": "Пошук", "history": "Картка, історія і QR"}
LEGACY = {"dashboard": ("manager", "dashboard"), "tasks": ("manager", "tasks"), "submit": ("record", None),
          "draft": ("manager", "draft"), "review": ("manager", "review"), "search": ("kb", "search"),
          "assistant": ("ask", None), "media": ("video", None), "recs": ("manager", "recs"),
          "history": ("kb", "history"), "continuity": ("manager", "continuity"), "audit": ("manager", "audit")}

qp = st.query_params
users = [u for u in kg.users() if u["role"] != "system"]
user_ids = [u["user_id"] for u in users]
page = qp.get("page", "home")
tab = qp.get("tab")
if page in LEGACY:
    page, t2 = LEGACY[page]
    tab = tab or t2
if page not in AREAS:
    page = "home"
uid = qp.get("user") if qp.get("user") in user_ids else (user_ids[0] if user_ids else None)
me = kg.user(uid)


def uname(u_id):
    if not u_id:
        return "-"
    u = kg.user(u_id)
    return u["name"] if u else u_id


def user_label(u_id):
    u = kg.user(u_id)
    return f"{u['name']} · {ROLE_LABELS_UK[u['role']]}" + ("" if u["active"] else " · неактивний")


def link(p, **extra):
    q = {"page": p, "user": uid}
    q.update({k: v for k, v in extra.items() if v})
    return "?" + urlencode(q)


MODE = ("Демонстрація для захисту" if DEFENCE else "Демонстраційна база" if DEMO else "Дослідницький стан")
if not LIVE:
    MODE += " · без живих моделей"
st.markdown(UI.topbar(me["name"].split(",")[0], ROLE_LABELS_UK[me["role"]] + ("" if me["active"] else " (неактивний)"),
                      VERSION if MANAGED else "", link("profile"), MODE), unsafe_allow_html=True)


def nav_items():
    r = me["role"]
    m = lambda t: link("manager", tab=t)
    items = [("home", "Головна", "home", link("home"))]
    if r == "employee":
        items += [("record", "Фіксація досвіду", "mic", link("record")), ("kb", "База знань", "book", link("kb")),
                  ("ask", "Запитати ШІ", "chat", link("ask")), ("mytasks", "Мої завдання", "clip", link("mytasks"))]
    elif r == "reviewer":
        items += [("review", "Фахова перевірка", "check", m("review")), ("draft", "Проєкти ШІ", "clip", m("draft")),
                  ("kb", "База знань", "book", link("kb")), ("ask", "Запитати ШІ", "chat", link("ask"))]
    elif r == "manager":
        items += [("analytics", "Управлінська аналітика", "chart", link("analytics"))]
        if MANAGED:
            items += [("approval", "Затвердження", "stamp", m("approval"))]
        items += [("manager", "Кабінет керівника", "briefcase", m("dashboard")), ("kb", "База знань", "book", link("kb"))]
    else:
        items += [("analytics", "Управлінська аналітика", "chart", link("analytics")),
                  ("manager", "Кабінет", "briefcase", m("dashboard")), ("review", "Фахова перевірка", "check", m("review")),
                  ("kb", "База знань", "book", link("kb"))]
    if DEFENCE:
        items.append(("demo", "Демонстрація", "play", link("demo")))
    items.append(("profile", "Профіль", "user", link("profile")))
    return items


NAV_CUR = (tab if page == "manager" and tab in ("review", "approval", "draft") else page)
st.markdown(UI.tabs(nav_items(), NAV_CUR), unsafe_allow_html=True)
st.markdown(UI.mobile_nav([x for x in nav_items() if x[0] != "profile"][:4] + [x for x in nav_items() if x[0] == "profile"],
                          NAV_CUR), unsafe_allow_html=True)
if DEFENCE:
    st.markdown('<div class="kg-note"><b>Синтетичні дані.</b> Демонстрація для захисту: умовне металообробне підприємство Б, '
                'вигадані особи, синтетичні записи і синтезований голос. Показники процесів і знань - ілюстративні '
                'значення розділу 3 дисертації, не дані реального підприємства. <b>Режим:</b> '
                + ("живі локальні моделі." if LIVE else "без живих моделей (для підготовленого запису - записаний вихід "
                   "моделей, позначений на сторінці).") + '</div>', unsafe_allow_html=True)
elif DEMO:
    st.markdown('<div class="kg-note">Демонстраційна база: синтетичні записи розробницького набору і позначені '
                'демонстраційні записи. Це не результати оцінювального прогону.</div>', unsafe_allow_html=True)
elif RUN_DIR and Path(DB).resolve().parent.parent == RUN_DIR.resolve():
    st.markdown(f'<div class="kg-note">Стан після оцінювального прогону {html.escape(RUN_DIR.name)}: фактичні результати '
                'конвеєра на синтетичних даних; рішення ролей у сценарії змодельовано.</div>', unsafe_allow_html=True)


def back():
    st.markdown(UI.page_head(AREAS[page], SUBTITLES.get(page, "")), unsafe_allow_html=True)


def deny(e):
    st.error(f"Дію заблоковано правилами механізму: {UI.explain(e)}")


def tab_selector(tabs, default, service=None):
    """Основні вкладки - сегментований перемикач; службові (журнал, резервна копія тощо) - окремий рядок нижче."""
    service = service or {}
    allt = dict(tabs, **service)
    cur = tab if tab in allt else default
    choice = st.segmented_control("Розділ", list(tabs), default=cur if cur in tabs else None, format_func=tabs.get,
                                  label_visibility="collapsed", key=f"seg_{page}_{tab or 'default'}")
    if service:
        links = " · ".join((f"<b>{html.escape(v)}</b>" if k == cur else
                            f'<a href="{link(page, tab=k)}" target="_self">{html.escape(v)}</a>') for k, v in service.items())
        st.markdown(f'<div class="kg-back" style="margin:-4px 0 10px 2px">Службові розділи: {links}</div>',
                    unsafe_allow_html=True)
    return choice or cur


def show_card(content, ai_fields=None, status=None):
    """Картка знання. status: "approved" (затверджена версія) або None (проєкт чи версія на перевірці)."""
    ai_fields = ai_fields or []
    box = st.container(border=True)
    with box:
        _show_card_body(content, ai_fields, status)


def _show_card_body(content, ai_fields, status):
    def mark(f):
        return " (підготовлено ШІ)" if f in ai_fields else ""
    head = UI.pill("Затверджено", "ok") if status == "approved" else UI.pill("Проєкт ШІ · не перевірено", "ai") \
        if ai_fields else UI.pill("На перевірці", "wait")
    if status == "approved" and ai_fields:
        head += " " + UI.pill("Містить фрагменти, підготовлені ШІ", "off")
    st.markdown(f'<div class="kg-kcard" style="border:0;padding:0;margin:0 0 6px 0"><div class="kh"><span class="kt">'
                f'{html.escape(content.get("title") or "Картка знання")}</span><span>{head}</span></div></div>',
                unsafe_allow_html=True)
    st.markdown(f"**Суть{mark('summary')}:** {content.get('summary', '')}")
    cols = st.columns(2)
    with cols[0]:
        st.markdown(f"**Спостережені факти{mark('facts')}**")
        for x in content.get("facts", []):
            st.markdown(f"- {x}")
        st.markdown(f"**Вжиті дії{mark('actions')}**")
        for i, x in enumerate(content.get("actions", []), 1):
            st.markdown(f"{i}. {x}")
        st.markdown(f"**Результат{mark('outcomes')}**")
        for x in content.get("outcomes", []):
            st.markdown(f"- {x}")
    with cols[1]:
        st.markdown(f"**Повідомлені причини{mark('causes')}**")
        lab = {"confirmed": "підтверджено", "suspected": "припущення, потребує перевірки", "unknown": "не встановлено"}
        for c in content.get("causes", []):
            st.markdown(f"- {c['text']} · _{lab.get(c['certainty'], c['certainty'])}_")
        st.markdown(f"**Перевірена причина:** {content.get('verified_cause') or 'ще не визначено фахівцем'}")
        st.markdown(f"**Поради{mark('recommendations')}**")
        for x in content.get("recommendations", []):
            st.markdown(f"- {x}")
        if content.get("safety"):
            st.markdown(f"**Обмеження і вимоги безпеки:** {content['safety']}")
    cls = content.get("classification", {})
    src = content.get("source", {})
    st.caption(f"Підрозділ: {cls.get('department')} · проєкт: {cls.get('project')} · обладнання: {', '.join(cls.get('equipment', []))} · "
               f"технології: {', '.join(cls.get('technology', []))} · джерело: подання {src.get('submission_id')} "
               f"({ {'text': 'текст', 'audio': 'голос', 'video': 'відео'}.get(src.get('submission_kind'), src.get('submission_kind')) }), "
               f"автор {src.get('author_name')}" + (f", синтетичний випадок {src['source_case_id']}" if src.get("source_case_id") else ""))


def records_all():
    return [kg.record_row(r["record_id"]) for r in kg.conn.execute("SELECT record_id FROM records ORDER BY created_at")]


def save_upload(data: bytes, suffix: str) -> Path:
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    p = MEDIA_DIR / f"upload_{uuid.uuid4().hex[:10]}{suffix}"
    p.write_bytes(data)
    return p


def to_wav(src: Path) -> Path:
    import subprocess
    from kg.media import FFMPEG
    dst = src.with_name(src.stem + "_16k.wav")
    subprocess.run([FFMPEG, "-y", "-loglevel", "error", "-i", str(src), "-ac", "1", "-ar", "16000", str(dst)], check=True)
    return dst


def structure_and_draft(sub_id, text, task):
    """Live AI step with the frozen structuring prompt; the draft stays hidden until review."""
    from kg import structuring
    params = get_params()
    llm = get_llm()
    t = task or {}
    r = structuring.structure_narrative(llm, text, title=t.get("title", ""), department=t.get("department") or me["department"] or "",
                                        project=t.get("project") or "", max_tokens=params["structuring"]["max_tokens"],
                                        prompt_version=params.get("prompt_version", "p1"))
    rid = kg.create_ai_draft(sub_id, r["output"], r["flags"], llm.info(), access_level="department",
                             title=t.get("title") or (r["output"].get("summary") or "Новий практичний випадок")[:80])
    kg.send_to_review("kg_system", rid)
    return rid, r


def recorded_output(sha):
    """Записаний вихід локальних моделей для підготовленого синтетичного запису (лише демонстрація для захисту)."""
    p = DEFENCE_ASSETS / "recorded_outputs.json"
    if DEFENCE and p.exists():
        r = json.loads(p.read_text(encoding="utf-8"))
        if r.get("audio_sha256") == sha:
            return r
    return None


def draft_from_recorded(sub_id, task, rec):
    t = task or {}
    info = dict(rec["llm"])
    info["model_id"] = f'{info.get("model_id")} (записаний вихід {rec["recorded_at"][:10]})'
    rid = kg.create_ai_draft(sub_id, rec["structured"], rec["flags"], info, access_level="department",
                             title=t.get("title") or (rec["structured"].get("summary") or "Новий практичний випадок")[:80])
    kg.send_to_review("kg_system", rid)
    return rid


# ------------------------------------------------------------------ home
if page == "home":
    first = html.escape(me["name"].split(" (")[0].split(",")[0])
    role = me["role"]
    lead = {"employee": "Зафіксуйте досвід нетипової ситуації або знайдіть затверджене рішення.",
            "reviewer": "Перевірте проєкти карток, підготовлені штучним інтелектом, за контрольним переліком.",
            "manager": "Ризик утрати критичних знань, затвердження процедур і оцінка результатів трансформації.",
            "coordinator": "Стан механізму управління знаннями, безперервність і службові операції."}.get(role, "")
    st.markdown(UI.page_head(f"Вітаємо, {first}", lead), unsafe_allow_html=True)
    if role == "employee":
        tiles = [(link("record"), "mic", "Фіксація досвіду", "Розкажіть про проблему та її вирішення голосом або текстом"),
                 (link("kb"), "book", "База знань", "Пошук затверджених рішень і інструкцій"),
                 (link("ask"), "chat", "Запитати ШІ", "Відповідь лише із затверджених знань, з посиланнями"),
                 (link("video"), "video", "Інструкція з відео", "Відео роботи зі смартфона перетворюється на інструкцію")]
    elif role == "reviewer":
        tiles = [(link("manager", tab="review"), "check", "Фахова перевірка", "Контрольний перелік Д.6 для проєктів карток"),
                 (link("manager", tab="draft"), "clip", "Проєкти ШІ", "Позначки моделі: відсутні відомості, непідтверджені висновки"),
                 (link("kb"), "book", "База знань", "Затверджені картки, історія версій і QR-коди")]
    else:
        tiles = [(link("analytics"), "chart", "Управлінська аналітика", "Критичні знання, ризик утрати, результативність і "
                  "економічна оцінка")]
        if MANAGED and role == "manager":
            tiles.append((link("manager", tab="approval"), "stamp", "Затвердження власником", "Рішення про чинність процедур "
                          "після фахової перевірки"))
        tiles += [(link("manager", tab="dashboard"), "briefcase", "Кабінет керівника", "Доручення, рекомендації, стан механізму"),
                  (link("kb"), "book", "База знань", "Затверджені знання підприємства")]
    st.markdown('<div class="kg-grid">' + "".join(UI.tile(*t, big=(i == 0)) for i, t in enumerate(tiles)) + "</div>",
                unsafe_allow_html=True)
    if MANAGED and role in ("manager", "coordinator"):
        try:
            sm = kg.management_summary(uid)
            st.markdown(UI.section("Стан критичних знань"), unsafe_allow_html=True)
            c = st.columns(4)
            c[0].metric("Критичних знань", sm["knowledge_total"])
            c[1].metric("З одним носієм", sm["single_holder"])
            c[2].metric("Без носія (дефіцит)", sm["deficits"])
            c[3].metric("Перевірено і затверджено", sm["verified"])
        except PermissionDenied:
            pass
    pend = [r for r in records_all() if r["state"] in ("review", "revision")]
    mine = [t for t in kg.tasks("assigned") if t["assignee"] == uid]
    notes = []
    if me["role"] in ("reviewer", "coordinator") and pend:
        notes.append(f'<a href="{link("manager", tab="review")}" target="_self">На перевірці: {len(pend)}</a>')
    if MANAGED and me["role"] == "manager" and kg.owner_queue(uid):
        notes.append(f'<a href="{link("manager", tab="approval")}" target="_self">Чекають вашого затвердження: '
                     f'{len(kg.owner_queue(uid))}</a>')
    if mine:
        notes.append(f'<a href="{link("mytasks")}" target="_self">Мої доручення: {len(mine)}</a>')
    if notes:
        st.markdown(UI.section("Потребує уваги") + '<div class="kg-note">' + " · ".join(notes) + "</div>",
                    unsafe_allow_html=True)
    if DEFENCE:
        st.markdown(UI.section("Захист") + '<div class="kg-grid">' + UI.tile(
            link("demo"), "play", "Демонстрація для захисту", "Сценарій на 2-3 хвилини: гідравлічний прес, "
            "механізм затвердження, результативність і економічна оцінка") + "</div>", unsafe_allow_html=True)
    st.caption("Усі дані синтетичні. Проєкти, підготовлені штучним інтелектом, стають доступними працівникам лише після "
               + ("фахової перевірки і затвердження власником процесу." if MANAGED else "перевірки фахівцем."))

elif page == "demo":
    back()
    live_note = ("Живі локальні моделі ввімкнено: розпізнавання і структурування запису триває 1-2 хв."
                 if LIVE else "Режим без живих моделей: для підготовленого синтетичного запису показується записаний "
                 "вихід локальних моделей (на сторінці це позначено); помічник лише знаходить затверджені джерела.")
    st.markdown(f'<div class="kg-note">{html.escape(live_note)}</div>', unsafe_allow_html=True)
    q_search = "прес падає тиск олива спінена"
    plan = [
        ("1. Збереження критичного операційного знання", [
            ("mgr_b", "Ризик утрати знань", "Огляд аналітики: знання про діагностику гідравліки преса має одного носія; "
             "ризик утрати і найбільша критичність.", link("analytics", tab="overview") , "≈ 20 с"),
            ("w_press", "Фіксація досвіду", "Наладник розповідає про несправність преса (синтетичний запис) - ШІ готує "
             "проєкт картки, прихований до перевірки.", link("record"), "≈ 30 с")]),
        ("2. Організаційно-управлінський механізм", [
            ("rev_b", "Фахова перевірка", "Головний механік оцінює проєкт за переліком Д.6, вносить перевірену причину і "
             "вимоги безпеки.", link("manager", tab="review"), "≈ 30 с"),
            ("mgr_b", "Затвердження власником процесу", "Керівник дільниці затверджує процедуру - лише тепер вона чинна.",
             link("manager", tab="approval"), "≈ 15 с"),
            ("w_new", "База знань", "Новий працівник знаходить затверджену картку з джерелом, історією версій і QR-кодом.",
             link("kb", q=q_search), "≈ 15 с")]),
        ("3. Результативність трансформації та економічна доцільність", [
            ("mgr_b", "Результативність", "Інтегральний індекс результативності трансформації 58,9 % (ілюстративний пілот).",
             link("analytics", tab="effectiveness"), "≈ 15 с"),
            ("mgr_b", "Економіка і рішення", "Фінансова і економічна NPV, чутливість, крок правил рішення табл. 3.25.",
             link("analytics", tab="economics"), "≈ 30 с")]),
    ]
    for title, items in plan:
        st.markdown(UI.section(title), unsafe_allow_html=True)
        cells = []
        for who, what, desc, href, dur in items:
            href = href.replace(f"user={uid}", f"user={who}") if f"user={uid}" in href else href + f"&user={who}"
            u = kg.user(who) if who in user_ids else None
            role_txt = f"{u['name'].split(',')[0]} · {ROLE_LABELS_UK[u['role']]}" if u else who
            cells.append(f'<a class="kg-card" href="{href}" target="_self"><div class="cs">{html.escape(role_txt)} · '
                         f'{dur}</div><div class="ct" style="margin-top:4px">{html.escape(what)}</div>'
                         f'<div class="cs">{html.escape(desc)}</div></a>')
        st.markdown('<div class="kg-grid">' + "".join(cells) + "</div>", unsafe_allow_html=True)
    st.caption("Усі особи, процеси і показники вигадані або ілюстративні (розділ 3 дисертації).")

elif page == "profile":
    back()
    new = st.selectbox("Дослідницький користувач (симуляція ролі)", user_ids, index=user_ids.index(uid), format_func=user_label)
    if new != uid:
        st.query_params["user"] = new
        st.rerun()
    st.caption(f"Підрозділ: {me['department'] or '-'} · роль: {ROLE_LABELS_UK[me['role']]} · "
               f"{'активний' if me['active'] else 'деактивований'}. Автентифікації немає: роль обирається для дослідження.")

elif page == "mytasks":
    back()
    mine = [t for t in kg.tasks() if t["assignee"] == uid]
    if not mine:
        st.info("Доручень немає.")
    for t in mine[::-1]:
        st.markdown(f'<div><a class="kg-card" style="margin-bottom:8px" target="_self" href="{link("record")}">'
                    f'<div class="ct">{html.escape(t["title"])}</div><div class="cs">{KIND_UK.get(t["kind"], t["kind"])} · '
                    f'строк {t["due_date"] or "-"} · {TASK_STATUS_UK.get(t["status"], t["status"])}</div></a></div>',
                    unsafe_allow_html=True)

# ------------------------------------------------------------------ record experience
elif page == "record":
    back()
    mine = [t for t in kg.tasks() if t["assignee"] == uid and t["status"] == "assigned"]
    st.markdown(UI.steps(UI.WORKFLOW, 1), unsafe_allow_html=True)
    st.markdown("Розкажіть своїми словами, що сталося, що ви помітили, що зробили і чим закінчилося. Можна написати текст, "
                "записати голос або завантажити запис з телефону.")
    opts = ["-"] + [t["task_id"] for t in mine]
    task_id = st.selectbox("Доручення керівника", opts, index=1 if len(opts) > 1 else 0,
                           format_func=lambda x: "без доручення" if x == "-" else
                           next(f"{t['title']} (строк {t['due_date']})" for t in mine if t["task_id"] == x))
    text = st.text_area("Текстом", height=120, placeholder="Наприклад: після переналагодження лінії детектор почав ...")
    voice = st.audio_input("Записати голосом (мікрофон браузера)")
    upl = st.file_uploader("Або завантажте аудіо з телефону", type=["wav", "m4a", "mp3", "aac", "ogg", "webm", "mp4"])
    demo_voice = False
    if DEFENCE and (DEFENCE_ASSETS / "press_voice.wav").exists():
        demo_voice = st.checkbox("Використати підготовлений синтетичний запис розповіді (голос Lesya, демонстрація)")
    if st.button("Надіслати", type="primary"):
        task = next((t for t in mine if t["task_id"] == task_id), None)
        try:
            media_id, kind, body, recorded = None, "text", text.strip(), None
            data, fname = None, None
            if voice is not None:
                data, fname = voice.getvalue(), "voice.wav"
            elif upl is not None:
                data, fname = upl.getvalue(), upl.name
            elif demo_voice:
                data, fname = (DEFENCE_ASSETS / "press_voice.wav").read_bytes(), "press_voice.wav"
            if data:
                suffix = MT.validate_upload(data, fname, "audio")
                src = save_upload(data, suffix)
                media_id = kg.register_media(src, "audio")
                kind = "audio"
                recorded = recorded_output(MT.sha256(src))
                tr_text = None
                if LIVE:
                    try:
                        with st.spinner("Розпізнавання мовлення локальною моделлю whisper..."):
                            tr_text = get_asr().transcribe(to_wav(src))["text"]
                    except Exception as e:  # noqa: BLE001 - модель або ffmpeg недоступні
                        st.warning(f"Локальна модель розпізнавання мовлення недоступна ({type(e).__name__}).")
                if tr_text is None and recorded:
                    tr_text = recorded["transcript"]
                    st.caption("Показано записаний вихід локальної моделі whisper для цього синтетичного запису.")
                if tr_text:
                    body = (body + "\n" + tr_text).strip()
                    st.markdown("**Розшифровка:** " + tr_text)
                elif not body:
                    st.error("Запис збережено, але розпізнати мовлення не вдалося. Додайте короткий текст або повторіть "
                             "спробу, коли локальна модель буде доступна.")
                    st.stop()
            if not body:
                st.warning("Додайте текст або запис голосу.")
            else:
                sub = kg.submit(uid, task["task_id"] if task else None, kind, body, media_id=media_id)
                st.success(f"Подання {sub} прийнято.")
                rid = None
                if LIVE:
                    try:
                        with st.spinner("Структурування локальною мовною моделлю..."):
                            rid, _ = structure_and_draft(sub, body, task)
                    except Exception as e:  # noqa: BLE001
                        st.warning(f"Локальна мовна модель недоступна ({type(e).__name__}). Подання збережено; проєкт "
                                   "картки можна підготувати пізніше.")
                if rid is None and recorded:
                    rid = draft_from_recorded(sub, task, recorded)
                    st.caption("Проєкт підготовлено із записаного виходу локальної моделі Qwen2.5-7B-Instruct "
                               "(демонстрація без живих моделей).")
                if rid:
                    st.markdown(UI.steps(UI.WORKFLOW, 3), unsafe_allow_html=True)
                    st.info(f"Проєкт картки {rid} підготовлено і передано фахівцю з перевірки. До "
                            + ("фахової перевірки і затвердження власником процесу" if MANAGED else "затвердження")
                            + " він недоступний іншим працівникам.")
                elif not LIVE:
                    st.caption("Обробку штучним інтелектом у цьому запуску вимкнено (KG_LIVE_MODELS=1 вмикає її).")
        except MT.UploadError as e:
            st.error(str(e))
        except (PermissionDenied, WorkflowError) as e:
            deny(e)
    subs = [dict(r) for r in kg.conn.execute("SELECT s.*, t.title FROM submissions s LEFT JOIN documentation_tasks t "
                                              "ON s.task_id=t.task_id ORDER BY s.created_at DESC LIMIT 12")]
    with st.expander("Останні подання (текст, голос, відео)", expanded=qp.get("subs") == "1"):
        st.dataframe([{"подання": s["submission_id"], "доручення": s["title"], "автор": uname(s["author_id"]),
                       "спосіб": {"text": "текст", "audio": "голос", "video": "відео"}[s["kind"]],
                       "медіафайл": s["media_id"] or "", "текст або розшифровка": (s["text"] or "")[:110]} for s in subs],
                     hide_index=True, use_container_width=True)

# ------------------------------------------------------------------ video
elif page == "video":
    back()
    st.markdown("Зніміть на смартфон, як виконується робота, і пояснюйте кроки вголос. Система розпізнає мовлення, поділить "
                "запис на етапи, вибере ключові кадри, підготує фрагменти, слайди, інструкцію і контрольний перелік. "
                "Проєкт інструкції стає доступним лише після перевірки.")
    with st.form("vid"):
        title = st.text_input("Назва роботи", "Інструкція з відео")
        vid = st.file_uploader("Відео з телефону", type=["mp4", "mov", "m4v", "webm"])
        go = st.form_submit_button("Створити проєкт інструкції", type="primary")
    if go and vid is not None:
        try:
            src = save_upload(vid.getvalue(), MT.validate_upload(vid.getvalue(), vid.name, "video"))
            media_id = kg.register_media(src, "video")
            if not LIVE:
                kg.submit(uid, None, "video", f"Відео {vid.name}", media_id=media_id)
                st.caption("Обробку штучним інтелектом у цьому запуску вимкнено (KG_LIVE_MODELS=1 вмикає її).")
            else:
                from kg import media as kgmedia
                mp = get_params()["media"]
                out = MEDIA_DIR / f"{media_id}_materials"
                with st.spinner("Розпізнавання, етапи, кадри, фрагменти, слайди та інструкція..."):
                    wav = to_wav(src)
                    res = kgmedia.process_media(get_llm(), get_asr(), src, "video", media_id, out,
                                                scene_threshold=mp["scene_threshold"], seg_max_tokens=mp["seg_max_tokens"],
                                                audio_path=wav)
                kg.conn.execute("UPDATE media_files SET derived_json=? WHERE media_id=?",
                                (json.dumps(portable_derived({"transcript": res["transcript"]["text"], "materials": res["materials"],
                                             "pptx": res["pptx"], "documents": res["documents"],
                                             "keyframe_times": res["keyframe_times"]}), ensure_ascii=False), media_id))
                kg.conn.commit()
                sub = kg.submit(uid, None, "video", res["transcript"]["text"], media_id=media_id)
                structured = {"summary": f"Інструкція з {len(res['materials'])} кроків, підготовлена з відео",
                              "facts": [], "causes": [], "actions": [m["instruction"] for m in res["materials"]],
                              "outcomes": [], "recommendations": [x for m in res["materials"] for x in m["checklist"]],
                              "missing_information": [], "unsupported_conclusions": []}
                rid = kg.create_ai_draft(sub, structured, {}, get_llm().info(), title=title, kind="instruction")
                kg.send_to_review("kg_system", rid)
                st.success(f"Проєкт інструкції {rid} підготовлено і передано на перевірку.")
        except MT.UploadError as e:
            st.error(str(e))
        except (PermissionDenied, WorkflowError) as e:
            deny(e)
        except Exception as e:  # noqa: BLE001 - локальні моделі або ffmpeg
            st.error(f"Обробку відео не завершено ({type(e).__name__}). Відеофайл збережено; спробуйте ще раз.")
    rows = [dict(r) for r in kg.conn.execute("SELECT * FROM media_files ORDER BY created_at DESC")]
    rows = [r for r in rows if json.loads(r["derived_json"] or "{}").get("materials")]
    if rows:
        ids = [r["media_id"] for r in rows]
        pick = qp.get("media") if qp.get("media") in ids else ids[0]
        mid = st.selectbox("Підготовлені матеріали", ids, index=ids.index(pick))
        row = next(r for r in rows if r["media_id"] == mid)
        der = json.loads(row["derived_json"])
        st.caption("Матеріали наборів даних синтетичні: мовлення синтезовано (macOS TTS, голос Lesya), кадри - схематичні слайди.")
        mats = der.get("materials", [])
        if any(m.get("keyframe") for m in mats):
            st.markdown("**Ключові кадри етапів**")
            cols = st.columns(min(len(mats), 6))
            for i, m in enumerate(mats):
                kf = resolve_path(m.get("keyframe"))
                if kf and kf.exists():
                    cols[i % len(cols)].image(str(kf), caption=f"{m['start']:.1f}-{m['end']:.1f} с")
        l, r = st.columns([3, 2])
        with l:
            sl = resolve_path(mats[0].get("slide")) if mats else None
            if sl and sl.exists():
                st.markdown("**Попередній перегляд слайда**")
                st.image(str(sl))
        with r:
            st.markdown("**Фрагменти за етапами**")
            st.dataframe([{"крок": i + 1, "назва": m.get("title", ""), "початок, с": round(m["start"], 1),
                           "кінець, с": round(m["end"], 1), "фрагмент": Path(m["clip"]).name if m.get("clip") else "-"}
                          for i, m in enumerate(mats)], hide_index=True, use_container_width=True)
            st.markdown("**Контрольний перелік**")
            for i, m in enumerate(mats, 1):
                for x in m.get("checklist", []):
                    st.checkbox(f"Крок {i}: {x}", value=False, key=f"cl{mid}{i}{x}")
        docs = der.get("documents", {})
        st.caption(f"Файли: {Path(docs.get('docx', '-')).name}, {Path(docs.get('md', '-')).name}, "
                   f"{Path(der.get('pptx') or '-').name}; джерело {Path(row['path']).name}, SHA-256 {row['sha256'][:16]}...")

# ------------------------------------------------------------------ knowledge base
elif page == "kb":
    back()
    t = tab_selector(KB_TABS, "search")
    if t == "search":
        q = st.text_input("Що шукаєте?", qp.get("q", ""), placeholder="Опишіть ситуацію або введіть ключові слова")
        recs = kg.visible_records(uid) if me["active"] else []
        with st.expander("Фільтри: підрозділ, процес або проєкт, обладнання, технологія, автор",
                         expanded=any(qp.get(k) for k in ("dep", "prj", "eq", "tech", "author"))):
            c = st.columns(5)

            def sel(col, label, options, key, fmt=None):
                opts = [""] + sorted(options)
                v = qp.get(key, "")
                return col.selectbox(label, opts, index=opts.index(v) if v in opts else 0, format_func=fmt or (lambda x: x))
            dep = sel(c[0], "Підрозділ", {r["department"] for r in recs if r["department"]}, "dep")
            prj = sel(c[1], "Процес або проєкт", {r["project"] for r in recs if r["project"]}, "prj")
            eq = sel(c[2], "Обладнання", {e for r in recs for e in r["equipment"]}, "eq")
            tech = sel(c[3], "Технологія", {x for r in recs for x in r["technology"]}, "tech")
            auth = sel(c[4], "Автор", {r["author_id"] for r in recs}, "author", lambda x: kg.user(x)["name"] if x else "")
        filters = {"department": dep, "project": prj, "equipment": eq, "technology": tech, "author_id": auth}
        modes = {"hybrid": "За змістом (рекомендовано)", "kw": "Точний збіг слів"}
        mode = st.radio("Спосіб пошуку", list(modes), horizontal=True, format_func=modes.get,
                        index=list(modes).index(qp.get("mode", "hybrid")) if qp.get("mode", "hybrid") in modes else 0)
        if q or any(filters.values()):
            try:
                if q and mode == "hybrid":
                    hits = H.hybrid_search(kg, get_embedder(), uid, q, filters, get_params())
                elif q:
                    hits = kg.search(uid, q, filters, k=10)
                else:
                    hits = [{"record_id": r["record_id"], "title": r["title"]} for r in kg.visible_records(uid, filters)]
                st.caption(f"Знайдено {len(hits)} чинних записів, доступних цьому користувачу. Показано лише затверджені "
                           "знання; проєкти ШІ і записи на перевірці в пошуку не з’являються.")
                if q and not hits:
                    st.info("Затверджених знань за цим запитом немає. Запит записано як прогалину знань для керівника.")
                for h in hits:
                    rec = kg.record_row(h["record_id"])
                    a = kg.user(rec["author_id"])
                    v = kg._version(rec["record_id"], rec["current_version"])
                    st.markdown(f'<div><a class="kg-card" style="margin-bottom:8px" target="_self" '
                                f'href="{link("kb", tab="history", record=rec["record_id"])}"><div class="ct">'
                                f'{html.escape(rec["title"])}</div><div class="cs">{html.escape((v["content"].get("summary") or "")[:170])}</div>'
                                f'<div class="cs">{html.escape(rec["department"] or "")} · {html.escape(a["name"])}'
                                f'{"" if a["active"] else " (неактивний)"} · версія {rec["current_version"]} · '
                                f'{UI.pill("Затверджено", "ok")} <span class="kg-badge">чинний</span> <span class="kg-badge">{rec["record_id"]}</span></div></a></div>',
                                unsafe_allow_html=True)
            except PermissionDenied as e:
                deny(e)
    else:
        recs = [r for r in records_all() if r["current_version"] is not None and kg.can_view(uid, r["record_id"])]
        if not recs:
            st.info("Немає доступних чинних записів.")
            st.stop()
        ids = [r["record_id"] for r in recs]
        pick = qp.get("record") if qp.get("record") in ids else ids[0]
        rid = st.selectbox("Запис", ids, index=ids.index(pick), format_func=lambda x: f"{x}: {kg.record_row(x)['title']}")
        try:
            tok = kg.qr_token(rid)
            cur = kg.resolve_qr(uid, tok)
            l, r = st.columns([3, 1])
            with l:
                st.success(f"QR-код відкриває чинну версію {cur['version']['version']} (стан запису: "
                           f"{STATE_LABELS_UK[cur['record']['state']]}); автор {cur['author_name']}"
                           + ("" if cur["author_active"] else " (обліковий запис деактивовано)"))
                hist = kg.history(uid, rid)
                VS = {"approved": "затверджено", "superseded": "замінено", "in_review": "на перевірці", "draft": "проєкт",
                      "rework": "на доопрацюванні", "rejected": "відхилено"}
                st.markdown(UI.table(["версія", "стан", "створив", "час", "зміна"],
                                     [[h["version"], VS.get(h["status"], h["status"]), uname(h["created_by"]).split(",")[0],
                                       h["created_at"][:16].replace("T", " "), h["change_note"] or "-"] for h in hist],
                                     numeric=(0,)), unsafe_allow_html=True)
            with r:
                png = Path(DB).parent / "qr" / f"{rid}.png"
                if not png.exists():
                    kgqr.make_qr_png(tok, png)
                st.image(str(png), caption="QR-код робочого місця")
                st.caption(kgqr.qr_url(tok))
            st.markdown(UI.steps(UI.WORKFLOW, 6), unsafe_allow_html=True)
            show_card(cur["version"]["content"], cur["version"]["ai_fields"], status="approved")
        except (PermissionDenied, WorkflowError) as e:
            deny(e)

# ------------------------------------------------------------------ ask the AI
elif page == "ask":
    back()
    st.markdown("Помічник пояснює незнайоме завдання лише на підставі затверджених знань, з посиланнями на записи, і "
                "відмовляється відповідати, коли знань недостатньо.")
    result, question = None, None
    answers = []
    if not LIVE and RUN_DIR and (RUN_DIR / "E_assistant" / "answers.jsonl").exists():
        answers = [json.loads(l) for l in open(RUN_DIR / "E_assistant" / "answers.jsonl", encoding="utf-8")]
    if LIVE:
        question = st.text_area("Ваше запитання", qp.get("q", ""), height=90,
                                placeholder="Наприклад: детектор бракує пачки після переналагодження, що перевірити?")
        if st.button("Запитати", type="primary") or (qp.get("q") and qp.get("auto") == "1"):
            with st.spinner("Пошук у затверджених знаннях і підготовка відповіді локальною моделлю..."):
                if MANAGED:
                    try:
                        result = H.live_answer(kg, get_llm(), get_embedder(), uid, question, get_params(), managed=True)
                    except Exception as e:  # noqa: BLE001 - збій завантаження моделей: контрольоване повідомлення
                        st.error(f"Локальну модель не вдалося запустити ({type(e).__name__}). Відповідь не сформовано.")
                        result = None
                    if result is None:
                        st.warning("Недостатньо затверджених знань для відповіді: немає доступних вам затверджених записів.")
                else:
                    result = H.live_answer(kg, get_llm(), get_embedder(), uid, question, get_params())
    elif DEFENCE:
        # режим без живої моделі: лише пошук затверджених джерел; відповідь не генерується і не імітується
        st.markdown('<div class="kg-note" data-kg-mode="no-live-model">Режим без живої моделі: локальну мовну модель у '
                    'цьому запуску не завантажено. Показано лише затверджені записи, знайдені пошуком за ключовими '
                    'словами; відповідь штучного інтелекту не генерується і не підставляється із запису.</div>',
                    unsafe_allow_html=True)
        question = st.text_area("Ваше запитання", qp.get("q", ""), height=90)
        if question.strip() and (st.button("Знайти джерела", type="primary") or qp.get("auto") == "1"):
            try:
                hits = kg.search(uid, question, k=3)
            except PermissionDenied as e:
                deny(e)
                hits = []
            hits = [h for h in hits if kg.can_view(uid, h["record_id"])]
            if not hits:
                st.warning("Недостатньо затверджених знань для відповіді. Запитання записано як прогалину знань для керівника.")
            else:
                st.markdown("**Знайдені затверджені джерела (без згенерованої відповіді):** "
                            + ", ".join(h["record_id"] for h in hits))
                for h in hits:
                    rec = kg.get_record(uid, h["record_id"])
                    st.markdown(f'<a target="_self" href="{link("kb", tab="history", record=h["record_id"])}">'
                                f'{h["record_id"]}</a>: {html.escape(rec["record"]["title"])} · версія '
                                f'{rec["version"]["version"]}', unsafe_allow_html=True)
    elif answers:
        st.caption("Відповіді записано під час прогону експерименту E (локальна модель, жадібне декодування).")
        ids = [a["task"]["task_id"] for a in answers]
        pick = qp.get("task") if qp.get("task") in ids else ids[0]
        tid = st.selectbox("Запитання працівника", ids, index=ids.index(pick),
                           format_func=lambda x: next(a["task"]["question"][:110] for a in answers if a["task"]["task_id"] == x))
        a = next(a for a in answers if a["task"]["task_id"] == tid)
        question, result = a["task"]["question"], a["result"]
    else:
        st.info("Живий режим вимкнено, записаних відповідей немає.")
    if result:
        st.markdown(f"**Запитання:** {question}")
        if result["abstained"]:
            st.warning("Недостатньо затверджених знань для відповіді. Запитання записано як прогалину знань для керівника.")
            if result.get("abstain_reason"):
                from kg.grounding import REASONS_UK
                st.caption("Причина відмови: " + REASONS_UK.get(result["abstain_reason"], result["abstain_reason"]) + ".")
        else:
            st.markdown(result["answer"])
            mk = mark_commands(result["answer"])
            if mk["commands"]:
                st.error(WARNING_UK)
                for cmd in mk["commands"][:6]:
                    st.code(cmd, language="text")
        st.markdown("**Джерела (затверджені записи):** " + (", ".join(result["cited"]) or "немає"))
        for cid in result["cited"]:
            try:
                rec = kg.get_record(uid, cid)
                st.markdown(f'<a target="_self" href="{link("kb", tab="history", record=cid)}">{cid}</a>: '
                            f'{html.escape(rec["record"]["title"])} · версія {rec["version"]["version"]} · автор '
                            f'{html.escape(rec["author_name"])}', unsafe_allow_html=True)
            except (PermissionDenied, WorkflowError) as e:
                st.caption(f"{cid}: недоступний цьому користувачу ({UI.explain(e)})")
        if result.get("grounding", {}).get("ok"):
            st.caption("Перевірка джерел: кожне посилання веде на затверджений запис, доступний вам і переданий моделі, "
                       "кожен пункт має посилання. Це перевіряє джерела, а не фактичну правильність відповіді: звіряйтеся "
                       "з карткою.")
        st.caption(f"Кандидати пошуку (не джерела відповіді): {', '.join(result['retrieved']) or '-'} · подібність "
                   f"{result['signals']['sem_top1']:.3f} · {result['seconds']:.1f} с машинного часу")

# ------------------------------------------------------------------ management analytics (1.1)
elif page == "analytics":
    back()
    AN.render(kg, me, uid, tab, MANAGED, link)

# ------------------------------------------------------------------ manager cabinet
elif page == "manager":
    back()
    t = tab_selector(MANAGER_TABS, "dashboard" if me["role"] in ("manager", "coordinator") else "review", SERVICE_TABS)
    if t == "dashboard":
        try:
            d = kg.dashboard(uid)
        except PermissionDenied as e:
            deny(e)
            st.stop()
        tasks = {r["status"]: r["n"] for r in d["tasks"]}
        states = {r["state"]: r["n"] for r in d["record_states"]}
        recs = {r["status"]: r["n"] for r in d["recommendations"]}
        gaps = {r["source"]: r["n"] for r in d["gaps"]}
        c = st.columns(6)
        c[0].metric("Доручень відкрито", tasks.get("assigned", 0) + tasks.get("submitted", 0))
        c[1].metric("На перевірці", len(d["pending_reviews"]))
        c[2].metric("Чинних записів", states.get("approved", 0))
        c[3].metric("Прогалини знань", sum(gaps.values()))
        c[4].metric("Пропозицій без рішення", recs.get("proposal", 0))
        c[5].metric("Заходів із вдосконалення", sum(r["n"] for r in d["measures"]))
        l, r = st.columns(2)
        with l:
            st.markdown("**Доручення на фіксацію за станом**")
            st.dataframe([{"стан": TASK_STATUS_UK.get(k, k), "кількість": v} for k, v in tasks.items()], hide_index=True,
                         use_container_width=True)
            st.markdown("**Очікують перевірки і затвердження**")
            st.dataframe([{"запис": x["record_id"], "назва": x["title"], "підрозділ": x["department"],
                           "стан": STATE_LABELS_UK[x["state"]]} for x in d["pending_reviews"]], hide_index=True,
                         use_container_width=True)
        with r:
            st.markdown("**Прогалини знань (відмови помічника, пошук без результату)**")
            st.dataframe([{"джерело": GAP_UK.get(g["source"], g["source"]), "запит": g["text"][:90]} for g in kg.gaps()[:8]],
                         hide_index=True, use_container_width=True)
            st.markdown("**Заходи із вдосконалення**")
            st.dataframe([{"захід": m["text"][:80], "відповідальний": uname(m["owner_id"]), "строк": m["due_date"] or "-",
                           "стан": {"planned": "заплановано", "in_progress": "виконується", "done": "виконано"}.get(m["status"], m["status"])}
                          for m in kg.measures()], hide_index=True, use_container_width=True)
        st.caption(f"Невирішених питань у затверджених картках (відсутні відомості): {d['open_missing_information_items']}. "
                   f"Записи деактивованих авторів, що лишаються доступними: {sum(x['n'] for x in d['records_of_inactive_authors'])}.")
    elif t == "tasks":
        if me["role"] == "manager":
            with st.form("assign"):
                emps = [u for u in users if u["role"] == "employee" and u["active"]]
                who = st.selectbox("Виконавець", [u["user_id"] for u in emps], format_func=user_label)
                title = st.text_input("Що зафіксувати", "Зафіксувати незвичну ситуацію на дільниці")
                kind = st.selectbox("Вид", ["incident", "instruction", "lesson"], format_func=KIND_UK.get)
                due = st.text_input("Строк", "2027-01-31")
                if st.form_submit_button("Доручити", type="primary"):
                    try:
                        st.success(f"Доручення {kg.assign_task(uid, who, title, kind=kind, due_date=due)} створено")
                    except (PermissionDenied, WorkflowError) as e:
                        deny(e)
        else:
            st.info("Доручати фіксацію досвіду може лише керівник.")
        st.dataframe([{"доручення": x["task_id"], "що зафіксувати": x["title"], "вид": KIND_UK.get(x["kind"], x["kind"]),
                       "доручив": uname(x["assigned_by"]), "виконавець": uname(x["assignee"]), "строк": x["due_date"] or "-",
                       "стан": TASK_STATUS_UK.get(x["status"], x["status"])} for x in kg.tasks()][::-1],
                     hide_index=True, use_container_width=True)
    elif t == "review":
        pending = [r for r in records_all() if r["state"] in ("review", "revision")
                   and not (MANAGED and kg.expert_verified(r["record_id"], r["latest_version"]))]
        st.markdown("Контрольний перелік таблиці Д.6. " + ("Після схвалення за всіма критеріями запис переходить до власника "
                    "процесу; чинним він стає лише після його затвердження." if MANAGED else
                    "Запис стає чинним лише тоді, коли за всіма критеріями ухвалено \"так\"."))
        if not pending:
            st.info("Немає записів, що очікують перевірки.")
        else:
            ids = [r["record_id"] for r in pending]
            pick = qp.get("record") if qp.get("record") in ids else ids[0]
            rid = st.selectbox("Запис на перевірці", ids, index=ids.index(pick), format_func=lambda x: f"{x}: {kg.record_row(x)['title']}")
            try:
                d = kg.draft_for_review(uid, rid)
                st.markdown(UI.steps(UI.WORKFLOW, 3), unsafe_allow_html=True)
                st.warning(d["version"]["content"]["ai_marking"]["label_uk"])
                show_card(d["version"]["content"], d["version"]["ai_fields"])
                fl = d["version"]["flags"]
                if fl.get("missing_information"):
                    st.markdown("**Чого бракує (запитання до працівника):** " + "; ".join(fl["missing_information"]))
                with st.form("rev"):
                    ch = {k: st.radio(v, ["так", "ні", "доопрацювати"], horizontal=True, key=f"{k}_{rid}",
                                   index=None if MANAGED else 0)
                          for k, v in CHECKLIST.items()}
                    vc = st.text_input("Перевірена причина (якщо встановлено)", key=f"vc_{rid}")
                    sf = st.text_input("Обмеження і вимоги безпеки", key=f"sf_{rid}")
                    comment = st.text_input("Коментар фахівця", key=f"cm_{rid}")
                    if st.form_submit_button("Ухвалити рішення", type="primary"):
                        try:
                            if any(v is None for v in ch.values()):
                                raise WorkflowError("оцініть усі критерії контрольного переліку")
                            dec = kg.review(uid, rid, ch, comment, verified_cause=vc.strip() or None,
                                            safety=sf.strip() or None)
                            st.success(f"Рішення: {DECISION_UK.get(dec, dec)}." + (" Запис передано власнику процесу на "
                                       "затвердження." if MANAGED and dec == "approve" else ""))
                        except (PermissionDenied, WorkflowError) as e:
                            deny(e)
                if st.button("Опублікувати без перевірки (перевірка блокування)"):
                    try:
                        kg.publish(uid, rid)
                    except PermissionDenied as e:
                        deny(e)
            except PermissionDenied as e:
                deny(e)
        st.markdown("**Останні рішення фахівців з перевірки**")
        st.dataframe([{"запис": r["record_id"], "версія": r["version"], "фахівець": uname(r["reviewer_id"]),
                       "рішення": DECISION_UK.get(r["decision"], r["decision"]),
                       "коментар": (r["comment"] or "")[:80], "час": r["decided_at"][:19]}
                      for r in kg.conn.execute("SELECT * FROM reviews ORDER BY review_id DESC LIMIT 12")],
                     hide_index=True, use_container_width=True)
    elif t == "draft":
        if me["role"] not in ACTION_ROLES["view_draft"]:
            # назви і зміст незатверджених проєктів не показуються навіть у списку (доступ за параметром URL теж)
            try:
                kg.draft_for_review(uid, qp.get("record") or "-")
            except PermissionDenied as e:
                deny(e)
            st.stop()
        recs = records_all()
        if not recs:
            st.info("Записів немає.")
            st.stop()
        ids = [r["record_id"] for r in recs]
        pick = qp.get("record") if qp.get("record") in ids else ids[0]
        rid = st.selectbox("Запис", ids, index=ids.index(pick), format_func=lambda x: f"{x}: {kg.record_row(x)['title']}")
        try:
            kg.draft_for_review(uid, rid)
            first = kg._version(rid, 1)
            st.markdown(UI.steps(UI.WORKFLOW, UI.workflow_stage(kg.record_row(rid), MANAGED and kg.expert_verified(
                rid, kg.record_row(rid)["latest_version"]))), unsafe_allow_html=True)
            st.warning(first["content"]["ai_marking"]["label_uk"] + f" · модель {first['content']['ai_marking']['generated_by']}")
            show_card(first["content"], first["ai_fields"])
            fl = first["flags"]
            st.markdown("#### Позначки для фахівця з перевірки")
            c1, c2 = st.columns(2)
            with c1:
                st.markdown("**Відсутні відомості (запитання до працівника)**")
                for x in fl.get("missing_information", []):
                    st.markdown(f"- {x}")
                st.markdown("**Непідтверджені висновки**")
                for x in fl.get("unsupported_conclusions", []) or ["(модель не позначила)"]:
                    st.markdown(f"- {x}")
            with c2:
                st.markdown("**Автоматичні перевірки узгодженості з вихідним текстом**")
                st.markdown(f"- Числа, яких немає у вихідному тексті: {', '.join(fl.get('novel_numbers', [])) or 'немає'}")
                st.markdown(f"- Технічні позначення, яких немає у вихідному тексті: {', '.join(fl.get('novel_technical_tokens', [])) or 'немає'}")
                weak = fl.get("weakly_supported_statements", [])
                st.markdown(f"- Твердження зі слабкою опорою на текст: {len(weak)}")
                for w in weak[:4]:
                    st.markdown(f"  - _{w['text']}_ (опора {w['support']})")
                st.markdown(f"- Причина подана як підтверджена, хоча працівник сумнівався: "
                            f"{len(fl.get('confirmed_cause_with_hedged_source', []))}")
            with st.expander("Вихідне подання працівника (джерело)"):
                st.write(kg.submission(first["source_submission_id"])["text"])
        except PermissionDenied as e:
            deny(e)
            st.info("Проєкти, підготовлені ШІ, до перевірки бачать лише фахівець з перевірки і координатор знань.")
    elif t == "recs":
        st.markdown("Рекомендації підготовлено локальною моделлю з накопичених затверджених карток. Лише керівник може "
                    "прийняти рекомендацію і перетворити її на захід із вдосконалення або відхилити з обґрунтуванням.")
        lab = {"proposal": "Пропозиція", "accepted": "Затверджено", "rejected": "Відхилено"}
        for r in kg.recommendations():
            with st.container(border=True):
                st.markdown(f"**{lab[r['status']]}** · {r['text']}")
                st.caption(f"Підстави: {', '.join(r['basis_records'])} · {r['rationale'][:200]}")
                if r["status"] != "proposal":
                    st.caption(f"Рішення: {r['decided_by']}, {r['decided_at'][:10]}: {r['justification']}")
                elif me["role"] == "manager":
                    c1, c2 = st.columns(2)
                    if c1.button("Прийняти як захід", key="a" + r["rec_id"]):
                        kg.decide_recommendation(uid, r["rec_id"], True, "Прийнято керівником")
                        st.rerun()
                    if c2.button("Відхилити", key="r" + r["rec_id"]):
                        kg.decide_recommendation(uid, r["rec_id"], False, "Відхилено керівником")
                        st.rerun()
        st.markdown("**Заходи із вдосконалення**")
        st.dataframe([{"захід": m["text"][:100], "рекомендація": m["rec_id"], "відповідальний": m["owner_id"],
                       "строк": m["due_date"], "стан": m["status"], "створив": m["created_by"]} for m in kg.measures()],
                     hide_index=True, use_container_width=True)
    elif t == "continuity":
        if me["role"] in ("coordinator", "manager"):
            with st.expander("Деактивувати обліковий запис працівника (звільнення, переведення)"):
                act = [u for u in kg.users() if u["active"] and u["role"] == "employee"]
                who = st.selectbox("Працівник", [u["user_id"] for u in act], format_func=user_label) if act else None
                if who and st.button("Деактивувати"):
                    try:
                        kg.deactivate_user(uid, who)
                        st.success(f"Обліковий запис {uname(who)} деактивовано. Затверджені знання автора лишаються доступними"
                                   + ("; показники ризику втрати знань в аналітиці перераховано." if MANAGED else "."))
                    except (PermissionDenied, WorkflowError) as e:
                        deny(e)
        inactive = [u for u in kg.users() if not u["active"]]
        st.markdown("Після деактивації облікового запису автора затверджене знання лишається доступним, знаходиться пошуком "
                    "і відкривається QR-кодом.")
        for u in inactive:
            recs = [r for r in records_all() if r["author_id"] == u["user_id"] and r["current_version"] is not None]
            with st.container(border=True):
                st.markdown(f"**{u['name']}** · {ROLE_LABELS_UK[u['role']]} · {u['department']} · обліковий запис деактивовано")
                for r in recs:
                    ok = kg.can_view(uid, r["record_id"])
                    st.markdown(f"- {r['record_id']}: {r['title']} · версія {r['current_version']} · "
                                + ("доступно поточному користувачу" if ok else "недоступно поточному користувачу за рівнем доступу"))
        st.markdown("**Події деактивації в журналі аудиту**")
        st.dataframe([{"час": e["ts"][:19], "хто": e["actor_id"], "дія": e["action"], "об'єкт": e["object_id"]}
                      for e in kg.conn.execute("SELECT * FROM audit_log WHERE action='deactivate_user' ORDER BY event_id")],
                     hide_index=True, use_container_width=True)
    elif t == "audit":
        try:
            log = kg.audit_log(uid, 300)
            st.dataframe([{"час": e["ts"][:19], "хто": uname(e["actor_id"]), "роль": ROLE_LABELS_UK.get(e["role"], e["role"] or "-"),
                           "дія": e["action"],
                           "об'єкт": e["object_id"], "дозволено": "так" if e["allowed"] else "ні",
                           "деталі": (e["details"] or "")[:100]} for e in log], hide_index=True, use_container_width=True)
        except PermissionDenied as e:
            deny(e)
    elif t == "approval":
        st.markdown("Затвердження власником процесу: після фахової перевірки керівник підрозділу, який відповідає за процес, "
                    "вирішує, чи стає проєкт чинною процедурою. Лише після цього знання бачать працівники.")
        if me["role"] != "manager":
            st.info("Затверджувати може лише керівник підрозділу як власник процесу.")
        queue = kg.owner_queue(uid) if me["role"] == "manager" else []
        if me["role"] == "manager" and not queue:
            st.info("Немає записів, що чекають вашого затвердження.")
        if queue:
            ids = [r["record_id"] for r in queue]
            pick = qp.get("record") if qp.get("record") in ids else ids[0]
            rid = st.selectbox("Запис після фахової перевірки", ids, index=ids.index(pick),
                               format_func=lambda x: f"{x}: {kg.record_row(x)['title']}")
            rec = kg.record_row(rid)
            v = kg._version(rid, rec["latest_version"])
            rv = kg.conn.execute("SELECT * FROM reviews WHERE record_id=? AND version=? AND decision='approve' "
                                 "ORDER BY review_id DESC", (rid, rec["latest_version"])).fetchone()
            st.success(f"Фахову перевірку пройдено: {uname(rv['reviewer_id'])}, {rv['decided_at'][:16].replace('T', ' ')}"
                       + (f" · коментар: {rv['comment']}" if rv["comment"] else ""))
            st.markdown(UI.steps(UI.WORKFLOW, 4), unsafe_allow_html=True)
            show_card(v["content"], v["ai_fields"])
            with st.expander("Вихідне подання працівника (джерело)"):
                sub = kg.submission(v["source_submission_id"]) if v["source_submission_id"] else None
                st.write(sub["text"] if sub else "-")
            with st.form("owner"):
                comment = st.text_input("Коментар власника процесу")
                c1, c2 = st.columns(2)
                ok = c1.form_submit_button("Затвердити як чинну процедуру", type="primary")
                back_ = c2.form_submit_button("Повернути на доопрацювання")
                if ok or back_:
                    try:
                        dec = kg.owner_approve(uid, rid, ok, comment)
                        st.success("Запис затверджено і опубліковано." if dec == "approve" else "Запис повернуто на доопрацювання.")
                    except (PermissionDenied, WorkflowError) as e:
                        deny(e)
        st.markdown("**Останні рішення власників процесів**")
        st.dataframe([{"запис": r["record_id"], "версія": r["version"], "власник процесу": uname(r["owner_id"]),
                       "рішення": DECISION_UK.get(r["decision"], r["decision"]), "коментар": (r["comment"] or "")[:80],
                       "час": r["decided_at"][:19]}
                      for r in kg.conn.execute("SELECT * FROM owner_approvals ORDER BY approval_id DESC LIMIT 12")],
                     hide_index=True, use_container_width=True)
    elif t == "lifecycle":
        st.markdown("Життєвий цикл операційного знання: " + " → ".join(f"{n}. {lab}" for n, lab in LIFECYCLE) + ".")
        rows = []
        for r in records_all():
            lc = kg.lifecycle(r["record_id"])
            rows.append({"запис": r["record_id"], "назва": r["title"], "етап": f'{lc["stage"]}. {lc["stage_label"]}',
                         "версія": r["current_version"] or "-", "використань": lc["uses"],
                         "переглянути до": lc["review_due"] or "-", "автор": uname(r["author_id"])})
        st.dataframe(rows, hide_index=True, use_container_width=True)
        od = kg.overdue_reviews()
        st.caption(f"Записів, строк перегляду яких минув ({kg.review_months} міс. після затвердження): {len(od)}.")
    elif t == "backup":
        st.markdown("Резервні копії з перевіркою цілісності. Повна копія містить базу знань і файли теки демонстрації "
                    "(медіафайли, похідні матеріали, QR-коди) з маніфестом SHA-256; копія \"лише база даних\" медіафайлів "
                    "не містить. Відновлення дозволене лише для одноразової демонстраційної бази.")
        disposable = MT.is_disposable(DB)
        if me["role"] != "coordinator":
            st.info("Резервні копії створює координатор знань.")
        elif "results" in Path(DB).resolve().parts:
            st.info("Це стан оцінювального прогону: його файли заморожені, резервні копії тут не створюються.")
        else:
            chk = MT.integrity(DB)
            st.markdown(f"Цілісність поточної бази: {'в порядку' if chk['ok'] else 'ПОРУШЕНО'} "
                        f"(integrity_check: {chk['integrity_check']}, порушень зовнішніх ключів: {chk['foreign_key_violations']}).")
            c1, c2 = st.columns(2)
            if disposable and c1.button("Створити повну резервну копію (база і медіафайли)", type="primary"):
                try:
                    b = MT.backup_package(DB)
                    kg.audit(uid, "backup_full", "database", Path(b["path"]).name,
                             details={"sha256": b["sha256"], "files": b["files"], "external_media": b["external_media"]})
                    st.success(f"Повну копію створено: {Path(b['path']).name} · файлів: {b['files']} · SHA-256 "
                               f"{b['sha256'][:16]}... · цілісність бази: {'в порядку' if b['ok'] else 'порушено'}"
                               + (f" · поза текою демонстрації (не входять): {b['external_media']}" if b["external_media"] else ""))
                except Exception as e:  # noqa: BLE001
                    st.error(f"Повну копію не створено: {e}")
            if c2.button("Створити копію лише бази даних (без медіафайлів)", type="secondary" if disposable else "primary"):
                try:
                    b = MT.backup(DB, Path(DB).parent / "backups")
                    kg.audit(uid, "backup", "database", Path(b["path"]).name, details={"sha256": b["sha256"], "ok": b["ok"]})
                    st.success(f"Копію бази створено (без медіафайлів): {Path(b['path']).name} · SHA-256 {b['sha256'][:16]}... · "
                               f"цілісність: {'в порядку' if b['ok'] else 'порушено'}")
                except Exception as e:  # noqa: BLE001
                    st.error(f"Резервну копію не створено: {e}")
            bdir = Path(DB).parent / "backups"
            files = sorted(list(bdir.glob("*.zip")) + list(bdir.glob("*.sqlite")))[::-1] if bdir.exists() else []
            if files:
                st.dataframe([{"копія": b.name, "вид": "повна (база і файли)" if b.suffix == ".zip" else "лише база даних",
                               "розмір, КБ": round(b.stat().st_size / 1024)} for b in files],
                             hide_index=True, use_container_width=True)
            packages = [b for b in files if b.suffix == ".zip"]
            if disposable and packages:
                st.markdown("**Відновлення одноразової демонстраційної бази з повної копії**")
                pick = st.selectbox("Повна копія", [b.name for b in packages])
                sure = st.checkbox("Підтверджую: поточну базу і змінені файли буде замінено; попередній стан буде збережено "
                                   "в теці before_restore_... поруч із базою")
                if st.button("Відновити з повної копії", disabled=not sure):
                    try:
                        kg.conn.close()
                        get_kg.clear()
                        r = MT.restore_package(bdir / pick, DB)
                        # подію записано у відновлену базу (журнал попереднього стану збережено в before_restore_...)
                        get_kg(DB).audit(uid, "restore_full", "database", pick, details={
                            "confirmed": True, "previous_state": r["previous_state"], "files_written": len(r["files_written"]),
                            "files_overwritten": len(r["files_overwritten"]), "integrity_ok": r["ok"]})
                        st.session_state["kg_restore_msg"] = (
                            f"Відновлено з {pick}: файлів записано {len(r['files_written'])}, перезаписано "
                            f"{len(r['files_overwritten'])}; попередній стан: {r['previous_state']}; цілісність бази: "
                            f"{'в порядку' if r['ok'] else 'ПОРУШЕНО'}.")
                        st.rerun()
                    except Exception as e:  # noqa: BLE001
                        st.error(f"Відновлення не виконано: {e}")
            if st.session_state.get("kg_restore_msg"):
                st.success(st.session_state["kg_restore_msg"])
            if not disposable:
                st.caption("Ця база не є одноразовою демонстраційною: повна копія і відновлення недоступні, "
                           "можна створити лише копію бази даних.")
