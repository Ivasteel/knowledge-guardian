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
from kg.roles import ROLE_LABELS_UK, PermissionDenied  # noqa: E402
from kg.safety import WARNING_UK, mark_commands  # noqa: E402
from kg.workflow import CHECKLIST, STATE_LABELS_UK, KnowledgeGuardian, WorkflowError  # noqa: E402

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

st.set_page_config(page_title="Knowledge Guardian", layout="wide", initial_sidebar_state="collapsed")

ICON = {
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v1a7 7 0 0 0 14 0v-1"/><line x1="12" y1="18" x2="12" y2="22"/>',
    "video": '<rect x="2" y="6" width="14" height="12" rx="2"/><path d="M16 10l6-3v10l-6-3z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><line x1="16.5" y1="16.5" x2="21" y2="21"/>',
    "chat": '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
    "chart": '<polyline points="3 17 9 11 13 15 21 7"/><polyline points="15 7 21 7 21 13"/>',
    "home": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
    "book": '<path d="M4 4h6a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4z"/><path d="M20 4h-6a3 3 0 0 0-3 3"/><path d="M20 4v14h-7"/>',
    "clip": '<rect x="5" y="4" width="14" height="17" rx="2"/><rect x="9" y="2" width="6" height="4" rx="1"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
}


def icon(name, size=22):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="#111" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICON[name]}</svg>')


st.markdown("""
<style>
[data-testid="stAppViewContainer"] { background: #ffffff; }
.block-container { padding-top: 3.4rem; padding-bottom: 5.5rem; max-width: 1180px; }
.kg-head { display:flex; align-items:center; gap:10px; margin: 0 0 2px 0; }
.kg-head .t { font-size: 1.25rem; font-weight: 650; color:#111; }
.kg-sub { color:#666; font-size: .9rem; margin: 0 0 12px 0; }
.kg-card { display:block; border:1px solid #d9d9d9; border-radius:14px; padding:18px 16px; background:#fff;
           text-decoration:none !important; color:#111 !important; }
.kg-card:hover { border-color:#999; }
.kg-card .ct { font-weight: 650; font-size: 1.02rem; margin-top: 8px; color:#111; }
.kg-card .cs { color:#666; font-size: .88rem; margin-top: 2px; }
.kg-big { text-align:center; padding: 30px 16px; }
.kg-grid { display:grid; grid-template-columns: 1fr 1fr; gap: 12px; margin-top: 12px; }
.kg-note { border:1px solid #d9d9d9; border-radius:10px; padding:8px 12px; color:#444; font-size:.86rem; background:#fafafa;
           margin-bottom: 10px; }
.kg-back a { color:#333 !important; text-decoration:none; font-size:.92rem; }
.kg-nav { position: fixed; left:0; right:0; bottom:0; background:#fff; border-top:1px solid #ddd; display:none;
          justify-content: space-around; padding: 6px 0 10px 0; z-index: 1000; }
.kg-nav a { text-align:center; font-size:.72rem; color:#333 !important; text-decoration:none; }
.kg-badge { display:inline-block; border:1px solid #bbb; border-radius: 10px; padding: 0 8px; font-size:.76rem; color:#333; }
@media (max-width: 720px) {
  .kg-nav { display:flex; }
  .block-container { padding-left: .9rem; padding-right: .9rem; padding-top: .6rem; }
  header[data-testid="stHeader"] { display: none; }
}
</style>
""", unsafe_allow_html=True)


@st.cache_resource
def get_kg(path):
    return KnowledgeGuardian(path)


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

AREAS = {"home": "Головна", "record": "Записати досвід", "video": "Додати відео", "kb": "База знань",
         "ask": "Запитати ШІ", "manager": "Кабінет керівника", "profile": "Профіль", "mytasks": "Мої завдання"}
MANAGER_TABS = {"dashboard": "Панель", "tasks": "Доручення", "review": "Перевірка", "draft": "Проєкти ШІ",
                "recs": "Рекомендації", "continuity": "Безперервність", "audit": "Журнал"}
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


def user_label(u_id):
    u = kg.user(u_id)
    return f"{u['name']} · {ROLE_LABELS_UK[u['role']]}" + ("" if u["active"] else " · неактивний")


def link(p, **extra):
    q = {"page": p, "user": uid}
    q.update({k: v for k, v in extra.items() if v})
    return "?" + urlencode(q)


st.markdown(f'<div class="kg-head">{icon("shield", 24)}<span class="t">Knowledge Guardian</span></div>'
            f'<div class="kg-sub">Дослідницький прототип · {html.escape(user_label(uid))}</div>', unsafe_allow_html=True)
if DEMO:
    st.markdown('<div class="kg-note">Демонстраційна база: синтетичні записи розробницького набору і позначені '
                'демонстраційні записи. Це не результати оцінювального прогону.</div>', unsafe_allow_html=True)
elif RUN_DIR and Path(DB).resolve().parent.parent == RUN_DIR.resolve():
    st.markdown(f'<div class="kg-note">Стан після оцінювального прогону {html.escape(RUN_DIR.name)}: фактичні результати '
                'конвеєра на синтетичних даних; рішення ролей у сценарії змодельовано.</div>', unsafe_allow_html=True)
st.markdown(f'<div class="kg-nav"><a href="{link("home")}" target="_self">{icon("home")}<br>Головна</a>'
            f'<a href="{link("kb")}" target="_self">{icon("book")}<br>Знання</a>'
            f'<a href="{link("mytasks")}" target="_self">{icon("clip")}<br>Завдання</a>'
            f'<a href="{link("profile")}" target="_self">{icon("user")}<br>Профіль</a></div>', unsafe_allow_html=True)


def back():
    st.markdown(f'<div class="kg-back"><a href="{link("home")}" target="_self">← Головна</a></div>', unsafe_allow_html=True)
    st.markdown(f"### {AREAS[page]}")


def deny(e):
    st.error(f"Дію заблоковано правилами механізму: {e}")


def tab_selector(tabs, default):
    keys = list(tabs)
    cur = tab if tab in tabs else default
    choice = st.segmented_control("Розділ", keys, default=cur, format_func=tabs.get, label_visibility="collapsed",
                                  key=f"seg_{page}_{tab or 'default'}")
    return choice or cur


def show_card(content, ai_fields=None):
    ai_fields = ai_fields or []

    def mark(f):
        return " (підготовлено ШІ)" if f in ai_fields else ""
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
               f"({src.get('submission_kind')}), автор {src.get('author_name')}, синтетичний випадок {src.get('source_case_id')}")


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


# ------------------------------------------------------------------ home
if page == "home":
    st.markdown(f'<div class="kg-home"><a class="kg-card kg-big" href="{link("record")}" target="_self">{icon("mic", 34)}'
                f'<div class="ct">Записати досвід</div><div class="cs">Розкажіть про проблему та її вирішення</div></a>'
                f'<div class="kg-grid">'
                f'<a class="kg-card" href="{link("video")}" target="_self">{icon("video")}<div class="ct">Додати відео</div><div class="cs">Створення інструкцій</div></a>'
                f'<a class="kg-card" href="{link("kb")}" target="_self">{icon("search")}<div class="ct">База знань</div><div class="cs">Пошук досвіду</div></a>'
                f'<a class="kg-card" href="{link("ask")}" target="_self">{icon("chat")}<div class="ct">Запитати ШІ</div><div class="cs">Допомога працівнику</div></a>'
                f'<a class="kg-card" href="{link("manager")}" target="_self">{icon("chart")}<div class="ct">Керівнику</div><div class="cs">Контроль та рекомендації</div></a>'
                f'</div></div>', unsafe_allow_html=True)
    pend = [r for r in records_all() if r["state"] in ("review", "revision")]
    mine = [t for t in kg.tasks("assigned") if t["assignee"] == uid]
    notes = []
    if me["role"] in ("reviewer", "coordinator") and pend:
        notes.append(f'<a href="{link("manager", tab="review")}" target="_self">На перевірці: {len(pend)}</a>')
    if mine:
        notes.append(f'<a href="{link("mytasks")}" target="_self">Мої доручення: {len(mine)}</a>')
    if notes:
        st.markdown('<div style="margin-top:14px" class="kg-note">' + " · ".join(notes) + "</div>", unsafe_allow_html=True)
    st.caption("Усі дані синтетичні. Проєкти, підготовлені штучним інтелектом, стають доступними працівникам лише після "
               "перевірки фахівцем.")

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
    st.markdown("Розкажіть своїми словами, що сталося, що ви помітили, що зробили і чим закінчилося. Можна написати текст, "
                "записати голос або завантажити запис з телефону.")
    opts = ["-"] + [t["task_id"] for t in mine]
    task_id = st.selectbox("Доручення керівника", opts, index=1 if len(opts) > 1 else 0,
                           format_func=lambda x: "без доручення" if x == "-" else
                           next(f"{t['title']} (строк {t['due_date']})" for t in mine if t["task_id"] == x))
    text = st.text_area("Текстом", height=120, placeholder="Наприклад: після переналагодження лінії детектор почав ...")
    voice = st.audio_input("Записати голосом (мікрофон браузера)")
    upl = st.file_uploader("Або завантажте аудіо з телефону", type=["wav", "m4a", "mp3", "aac", "ogg", "webm", "mp4"])
    if st.button("Надіслати", type="primary"):
        task = next((t for t in mine if t["task_id"] == task_id), None)
        try:
            media_id, kind, body = None, "text", text.strip()
            data = voice.getvalue() if voice is not None else (upl.getvalue() if upl is not None else None)
            if data:
                suffix = ".wav" if voice is not None else (Path(upl.name).suffix.lower() or ".m4a")
                src = save_upload(data, suffix)
                media_id = kg.register_media(src, "audio")
                kind = "audio"
                if LIVE:
                    with st.spinner("Розпізнавання мовлення локальною моделлю whisper..."):
                        tr = get_asr().transcribe(to_wav(src))
                    body = (body + "\n" + tr["text"]).strip()
                    st.markdown("**Розшифровка:** " + tr["text"])
            if not body:
                st.warning("Додайте текст або запис голосу.")
            else:
                sub = kg.submit(uid, task["task_id"] if task else None, kind, body, media_id=media_id)
                st.success(f"Подання {sub} прийнято.")
                if LIVE:
                    with st.spinner("Структурування локальною мовною моделлю..."):
                        rid, _ = structure_and_draft(sub, body, task)
                    st.info(f"Проєкт картки {rid} підготовлено і передано фахівцю з перевірки. До затвердження він "
                            "недоступний іншим працівникам.")
                else:
                    st.caption("Обробку штучним інтелектом у цьому запуску вимкнено (KG_LIVE_MODELS=1 вмикає її).")
        except (PermissionDenied, WorkflowError) as e:
            deny(e)
    subs = [dict(r) for r in kg.conn.execute("SELECT s.*, t.title FROM submissions s LEFT JOIN documentation_tasks t "
                                              "ON s.task_id=t.task_id ORDER BY s.created_at DESC LIMIT 12")]
    with st.expander("Останні подання (текст, голос, відео)", expanded=qp.get("subs") == "1"):
        st.dataframe([{"подання": s["submission_id"], "доручення": s["title"], "автор": s["author_id"],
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
            src = save_upload(vid.getvalue(), Path(vid.name).suffix.lower() or ".mp4")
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
                                (json.dumps({"transcript": res["transcript"]["text"], "materials": res["materials"],
                                             "pptx": res["pptx"], "documents": res["documents"],
                                             "keyframe_times": res["keyframe_times"]}, ensure_ascii=False), media_id))
                kg.conn.commit()
                sub = kg.submit(uid, None, "video", res["transcript"]["text"], media_id=media_id)
                structured = {"summary": f"Інструкція з {len(res['materials'])} кроків, підготовлена з відео",
                              "facts": [], "causes": [], "actions": [m["instruction"] for m in res["materials"]],
                              "outcomes": [], "recommendations": [x for m in res["materials"] for x in m["checklist"]],
                              "missing_information": [], "unsupported_conclusions": []}
                rid = kg.create_ai_draft(sub, structured, {}, get_llm().info(), title=title, kind="instruction")
                kg.send_to_review("kg_system", rid)
                st.success(f"Проєкт інструкції {rid} підготовлено і передано на перевірку.")
        except (PermissionDenied, WorkflowError) as e:
            deny(e)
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
                if m.get("keyframe") and Path(m["keyframe"]).exists():
                    cols[i % len(cols)].image(m["keyframe"], caption=f"{m['start']:.1f}-{m['end']:.1f} с")
        l, r = st.columns([3, 2])
        with l:
            if mats and mats[0].get("slide") and Path(mats[0]["slide"]).exists():
                st.markdown("**Попередній перегляд слайда**")
                st.image(mats[0]["slide"])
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
        with st.expander("Фільтри: підрозділ, проєкт, обладнання, технологія, автор",
                         expanded=any(qp.get(k) for k in ("dep", "prj", "eq", "tech", "author"))):
            c = st.columns(5)

            def sel(col, label, options, key, fmt=None):
                opts = [""] + sorted(options)
                v = qp.get(key, "")
                return col.selectbox(label, opts, index=opts.index(v) if v in opts else 0, format_func=fmt or (lambda x: x))
            dep = sel(c[0], "Підрозділ", {r["department"] for r in recs if r["department"]}, "dep")
            prj = sel(c[1], "Проєкт", {r["project"] for r in recs if r["project"]}, "prj")
            eq = sel(c[2], "Обладнання", {e for r in recs for e in r["equipment"]}, "eq")
            tech = sel(c[3], "Технологія", {x for r in recs for x in r["technology"]}, "tech")
            auth = sel(c[4], "Автор", {r["author_id"] for r in recs}, "author", lambda x: kg.user(x)["name"] if x else "")
        filters = {"department": dep, "project": prj, "equipment": eq, "technology": tech, "author_id": auth}
        modes = {"hybrid": "Природна мова (BM25 і семантичний)", "kw": "Ключові слова (FTS5 BM25)"}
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
                st.caption(f"Знайдено {len(hits)} чинних записів, доступних цьому користувачу.")
                for h in hits:
                    rec = kg.record_row(h["record_id"])
                    a = kg.user(rec["author_id"])
                    v = kg._version(rec["record_id"], rec["current_version"])
                    st.markdown(f'<div><a class="kg-card" style="margin-bottom:8px" target="_self" '
                                f'href="{link("kb", tab="history", record=rec["record_id"])}"><div class="ct">'
                                f'{html.escape(rec["title"])}</div><div class="cs">{html.escape((v["content"].get("summary") or "")[:170])}</div>'
                                f'<div class="cs">{html.escape(rec["department"] or "")} · {html.escape(a["name"])}'
                                f'{"" if a["active"] else " (неактивний)"} · версія {rec["current_version"]} · '
                                f'<span class="kg-badge">{rec["record_id"]}</span></div></a></div>', unsafe_allow_html=True)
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
                st.dataframe([{"версія": h["version"], "стан": h["status"], "створив": h["created_by"], "час": h["created_at"][:19],
                               "зміна": h["change_note"], "фрагменти ШІ": ", ".join(h["ai_fields"])} for h in hist],
                             hide_index=True, use_container_width=True)
            with r:
                png = Path(DB).parent / "qr" / f"{rid}.png"
                if not png.exists():
                    kgqr.make_qr_png(tok, png)
                st.image(str(png), caption="QR-код робочого місця")
                st.caption(kgqr.qr_url(tok))
            show_card(cur["version"]["content"])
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
                result = H.live_answer(kg, get_llm(), get_embedder(), uid, question, get_params())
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
                st.caption(f"{cid}: недоступний цьому користувачу ({e})")
        st.caption(f"Знайдено пошуком: {', '.join(result['retrieved'])} · подібність {result['signals']['sem_top1']:.3f} · "
                   f"{result['seconds']:.1f} с машинного часу")

# ------------------------------------------------------------------ manager cabinet
elif page == "manager":
    back()
    t = tab_selector(MANAGER_TABS, "dashboard" if me["role"] in ("manager", "coordinator") else "review")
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
            st.dataframe([{"захід": m["text"][:80], "відповідальний": m["owner_id"], "строк": m["due_date"], "стан": m["status"]}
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
                       "доручив": x["assigned_by"], "виконавець": x["assignee"], "строк": x["due_date"],
                       "стан": TASK_STATUS_UK.get(x["status"], x["status"])} for x in kg.tasks()][::-1],
                     hide_index=True, use_container_width=True)
    elif t == "review":
        pending = [r for r in records_all() if r["state"] in ("review", "revision")]
        st.markdown("Контрольний перелік таблиці Д.6. Запис стає чинним лише тоді, коли за всіма критеріями ухвалено \"так\".")
        if not pending:
            st.info("Немає записів, що очікують перевірки.")
        else:
            ids = [r["record_id"] for r in pending]
            pick = qp.get("record") if qp.get("record") in ids else ids[0]
            rid = st.selectbox("Запис на перевірці", ids, index=ids.index(pick), format_func=lambda x: f"{x}: {kg.record_row(x)['title']}")
            try:
                d = kg.draft_for_review(uid, rid)
                st.warning(d["version"]["content"]["ai_marking"]["label_uk"])
                show_card(d["version"]["content"], d["version"]["ai_fields"])
                fl = d["version"]["flags"]
                if fl.get("missing_information"):
                    st.markdown("**Чого бракує (запитання до працівника):** " + "; ".join(fl["missing_information"]))
                with st.form("rev"):
                    ch = {k: st.radio(v, ["так", "ні", "доопрацювати"], horizontal=True, key=k) for k, v in CHECKLIST.items()}
                    comment = st.text_input("Коментар фахівця")
                    if st.form_submit_button("Ухвалити рішення", type="primary"):
                        try:
                            st.success(f"Рішення: {kg.review(uid, rid, ch, comment)}")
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
        st.dataframe([{"запис": r["record_id"], "версія": r["version"], "фахівець": r["reviewer_id"], "рішення": r["decision"],
                       "коментар": (r["comment"] or "")[:80], "час": r["decided_at"][:19]}
                      for r in kg.conn.execute("SELECT * FROM reviews ORDER BY review_id DESC LIMIT 12")],
                     hide_index=True, use_container_width=True)
    elif t == "draft":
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
            st.dataframe([{"час": e["ts"][:19], "хто": e["actor_id"], "роль": e["role"], "дія": e["action"],
                           "об'єкт": e["object_id"], "дозволено": "так" if e["allowed"] else "ні",
                           "деталі": (e["details"] or "")[:100]} for e in log], hide_index=True, use_container_width=True)
        except PermissionDenied as e:
            deny(e)
