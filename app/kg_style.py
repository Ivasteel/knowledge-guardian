# -*- coding: utf-8 -*-
"""Візуальна система Knowledge Guardian (версія 1.1): кольори, типографіка, картки, статуси, навігація, етапи.

Стримана світла тема: темно-синій як основний колір, білий фон, нейтральні сірі. Без градієнтів, тіней і декоративних
елементів; іконки - лінійні SVG одного стилю. Лише HTML і CSS для Streamlit; логіка застосунку тут не міститься.
"""
from __future__ import annotations

import html

NAVY = "#1E3A5F"
NAVY_DARK = "#14273F"
INK = "#0F172A"
MUTED = "#64748B"
LINE = "#E2E8F0"
SOFT = "#F5F7FA"
# стримана палітра графіків: основний, допоміжний, нейтральний
CHART = [NAVY, "#5B7A9D", "#A9B8C9", "#CBD5E1"]

ICON = {
    "shield": '<path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/>',
    "mic": '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10v1a7 7 0 0 0 14 0v-1"/><line x1="12" y1="18" x2="12" y2="22"/>',
    "video": '<rect x="2" y="6" width="14" height="12" rx="2"/><path d="M16 10l6-3v10l-6-3z"/>',
    "search": '<circle cx="11" cy="11" r="7"/><line x1="16.5" y1="16.5" x2="21" y2="21"/>',
    "chat": '<path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z"/>',
    "chart": '<line x1="4" y1="20" x2="20" y2="20"/><rect x="6" y="11" width="3" height="7"/><rect x="11" y="7" width="3" height="11"/><rect x="16" y="13" width="3" height="5"/>',
    "home": '<path d="M3 11l9-8 9 8"/><path d="M5 10v10h14V10"/>',
    "book": '<path d="M4 4h6a3 3 0 0 1 3 3v13a2 2 0 0 0-2-2H4z"/><path d="M20 4h-6a3 3 0 0 0-3 3"/><path d="M20 4v14h-7"/>',
    "clip": '<rect x="5" y="4" width="14" height="17" rx="2"/><rect x="9" y="2" width="6" height="4" rx="1"/>',
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21c0-4 4-6 8-6s8 2 8 6"/>',
    "check": '<path d="M20 6L9 17l-5-5"/>',
    "stamp": '<path d="M9 3h6v6l2 3H7l2-3z"/><rect x="4" y="15" width="16" height="3" rx="1"/><line x1="6" y1="21" x2="18" y2="21"/>',
    "briefcase": '<rect x="3" y="7" width="18" height="13" rx="2"/><path d="M9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2"/>',
    "play": '<circle cx="12" cy="12" r="9"/><path d="M10 8l6 4-6 4z"/>',
}

CSS = f"""
<style>
:root {{ --kg-navy:{NAVY}; --kg-ink:{INK}; --kg-muted:{MUTED}; --kg-line:{LINE}; --kg-soft:{SOFT}; }}
html, body, [data-testid="stAppViewContainer"] {{ background:#fff; color:{INK};
  font-family: -apple-system, BlinkMacSystemFont, "Inter", "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }}
.block-container {{ padding-top: 1.2rem; padding-bottom: 5.5rem; max-width: 1240px; }}
header[data-testid="stHeader"] {{ background: transparent; height: 0; }}
h1, h2, h3, h4 {{ color:{INK}; letter-spacing:-0.01em; }}
p, li {{ line-height: 1.55; }}
/* шапка */
.kg-top {{ display:flex; align-items:center; justify-content:space-between; gap:16px; padding: 10px 0 12px 0;
  border-bottom:1px solid {LINE}; margin-bottom: 10px; flex-wrap: wrap; }}
.kg-brand {{ display:flex; align-items:center; gap:10px; }}
.kg-mark {{ width:30px; height:30px; border-radius:8px; background:{NAVY}; display:flex; align-items:center;
  justify-content:center; }}
.kg-name {{ font-weight:650; font-size:1.05rem; color:{INK}; white-space:nowrap; }}
.kg-brand, .kg-who span, .kg-who a, .kg-proto {{ white-space:nowrap; }}
.kg-brand {{ flex: 0 0 auto; }}
.kg-proto {{ font-size:.74rem; color:{MUTED}; border:1px solid {LINE}; border-radius:999px; padding:1px 8px; margin-left:4px; }}
.kg-who {{ display:flex; align-items:center; gap:8px; font-size:.84rem; color:{MUTED}; }}
.kg-who a {{ color:{NAVY} !important; text-decoration:none; border:1px solid {LINE}; border-radius:999px; padding:3px 10px; }}
.kg-who b {{ color:{INK}; font-weight:600; }}
.kg-mode {{ border:1px solid {LINE}; border-radius:999px; padding:2px 9px; font-size:.74rem; background:{SOFT}; }}
.kg-top {{ flex-wrap: nowrap; }}
@media (max-width: 1100px) {{ .kg-top {{ flex-wrap: wrap; }} }}
@media (max-width: 1700px) {{ .kg-mode {{ display:none; }} }}
/* навігація */
.kg-tabs {{ display:flex; gap:4px; flex-wrap:wrap; margin: 2px 0 14px 0; }}
.kg-tabs a {{ display:flex; align-items:center; gap:6px; padding:7px 12px; border-radius:8px; font-size:.9rem;
  color:{MUTED} !important; text-decoration:none; }}
.kg-tabs a:hover {{ background:{SOFT}; color:{INK} !important; }}
.kg-tabs a.on {{ background:#EEF2F7; color:{NAVY} !important; font-weight:600; }}
.kg-tabs a svg {{ stroke: currentColor; }}
/* заголовок сторінки */
.kg-page h1 {{ font-size:1.6rem; font-weight:650; margin: 6px 0 2px 0; padding:0; }}
.kg-page p {{ color:{MUTED}; margin: 0 0 14px 0; font-size:.95rem; }}
/* картки і плитки */
.kg-card {{ display:block; border:1px solid {LINE}; border-radius:12px; padding:16px; background:#fff;
  text-decoration:none !important; color:{INK} !important; height:100%; }}
a.kg-card:hover {{ border-color:#94A3B8; }}
.kg-card .ct {{ font-weight:600; font-size:1rem; margin-top:10px; color:{INK}; }}
.kg-card .cs {{ color:{MUTED}; font-size:.86rem; margin-top:3px; line-height:1.45; }}
.kg-card .ic {{ width:36px; height:36px; border-radius:9px; background:#EEF2F7; display:flex; align-items:center;
  justify-content:center; }}
.kg-card .ic svg {{ stroke:{NAVY}; }}
.kg-big {{ padding: 22px 18px; }}
.kg-grid {{ display:grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-top: 8px; }}
.kg-note {{ border:1px solid {LINE}; border-radius:10px; padding:9px 12px; color:#334155; font-size:.86rem;
  background:{SOFT}; margin-bottom: 12px; }}
.kg-note b {{ color:{INK}; }}
.kg-section {{ font-size:.78rem; text-transform:uppercase; letter-spacing:.06em; color:{MUTED}; font-weight:600;
  margin: 18px 0 8px 0; }}
/* статуси */
.kg-badge {{ display:inline-block; border:1px solid {LINE}; border-radius:999px; padding:1px 9px; font-size:.75rem;
  color:#334155; background:#fff; white-space:nowrap; }}
.kg-pill {{ display:inline-flex; align-items:center; gap:6px; border-radius:999px; padding:2px 10px; font-size:.78rem;
  font-weight:600; white-space:nowrap; }}
.kg-pill::before {{ content:""; width:7px; height:7px; border-radius:50%; background: currentColor; }}
.kg-pill.ok {{ background:#ECFDF3; color:#166534; }}
.kg-pill.ai {{ background:#FFF7ED; color:#9A3412; }}
.kg-pill.wait {{ background:#EFF6FF; color:#1E40AF; }}
.kg-pill.off {{ background:#F1F5F9; color:#475569; }}
.kg-pill.bad {{ background:#FEF2F2; color:#991B1B; }}
/* етапи процесу */
.kg-steps {{ display:flex; gap:0; margin: 6px 0 16px 0; flex-wrap:wrap; }}
.kg-step {{ flex:1 1 0; min-width:120px; display:flex; align-items:center; gap:8px; padding:8px 10px;
  border-top:3px solid {LINE}; font-size:.82rem; color:{MUTED}; }}
.kg-step .n {{ width:22px; height:22px; border-radius:50%; border:1px solid #CBD5E1; display:flex; align-items:center;
  justify-content:center; font-size:.75rem; flex: 0 0 22px; }}
.kg-step.done {{ border-top-color:{NAVY}; color:{INK}; }}
.kg-step.done .n {{ background:{NAVY}; border-color:{NAVY}; color:#fff; }}
.kg-step.cur {{ border-top-color:{NAVY}; color:{NAVY}; font-weight:600; }}
.kg-step.cur .n {{ border-color:{NAVY}; color:{NAVY}; }}
/* картка знання */
.kg-kcard {{ border:1px solid {LINE}; border-radius:12px; padding:16px 18px; margin: 6px 0 12px 0; background:#fff; }}
.kg-kcard.ai {{ border-left:1px solid {LINE}; background:#FFFCF8; }}
.kg-kcard .kh {{ display:flex; align-items:center; justify-content:space-between; gap:10px; margin-bottom:8px; flex-wrap:wrap; }}
.kg-kcard .kt {{ font-weight:650; font-size:1.05rem; color:{INK}; }}
/* показники (st.metric) як картки */
[data-testid="stMetric"] {{ border:1px solid {LINE}; border-radius:12px; padding:12px 14px; background:#fff; }}
[data-testid="stMetricLabel"] p {{ color:{MUTED}; font-size:.8rem; font-weight:500; }}
[data-testid="stMetricValue"] {{ color:{INK}; font-weight:650; font-size:1.55rem; }}
/* таблиці, вкладки, кнопки */
[data-testid="stDataFrame"] {{ border:1px solid {LINE}; border-radius:10px; }}
[data-testid="stExpander"] details {{ border:1px solid {LINE}; border-radius:10px; }}
.stButton > button, .stDownloadButton > button, [data-testid="stFormSubmitButton"] > button {{ border-radius:8px;
  font-weight:600; }}
[data-testid="stAlert"] {{ border-radius:10px; }}
.kg-back a {{ color:{MUTED} !important; text-decoration:none; font-size:.85rem; }}
/* мобільна нижня навігація */
.kg-nav {{ position: fixed; left:0; right:0; bottom:0; background:#fff; border-top:1px solid {LINE}; display:none;
  justify-content: space-around; padding: 6px 0 10px 0; z-index: 1000; }}
.kg-nav a {{ text-align:center; font-size:.7rem; color:{MUTED} !important; text-decoration:none; }}
.kg-nav a.on {{ color:{NAVY} !important; font-weight:600; }}
.kg-nav a svg {{ stroke: currentColor; }}
@media (max-width: 760px) {{
  .kg-nav {{ display:flex; }}
  .kg-who {{ flex-wrap: wrap; white-space: normal; }}
  .kg-who span {{ white-space: normal; }}
  .kg-proto {{ white-space: normal; }}
  /* показники по два в рядку на телефоні */
  [data-testid="stHorizontalBlock"]:has([data-testid="stMetric"]) {{ flex-wrap: wrap !important; gap: 8px !important; }}
  [data-testid="stColumn"]:has([data-testid="stMetric"]) {{ flex: 1 1 calc(50% - 8px) !important;
    min-width: calc(50% - 8px) !important; width: calc(50% - 8px) !important; }}
  [data-testid="stMetricValue"] {{ font-size:1.25rem; }}
  [data-testid="stMetricLabel"], [data-testid="stMetricLabel"] * {{ white-space: normal !important;
    overflow: visible !important; text-overflow: clip !important; }}
  .kg-nav a {{ font-size:.66rem; max-width: 20%; overflow-wrap:anywhere; }}
  .kg-tabs {{ display:none; }}
  .block-container {{ padding-left: .9rem; padding-right: .9rem; padding-top: .4rem; }}
  .kg-page h1 {{ font-size:1.3rem; }}
  .kg-who span.r {{ display:none; }}
  .kg-step {{ min-width: 46%; }}
}}
</style>
"""


def icon(name, size=20, color=None):
    stroke = color or "currentColor"
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{stroke}" stroke-width="1.7" '
            f'stroke-linecap="round" stroke-linejoin="round">{ICON[name]}</svg>')


def esc(x):
    return html.escape(str(x if x is not None else ""))


def topbar(user_name, role_label, version, profile_href, mode):
    return (f'<div class="kg-top"><div class="kg-brand"><div class="kg-mark">{icon("shield", 18, "#fff")}</div>'
            f'<span class="kg-name">Knowledge Guardian</span><span class="kg-proto">Дослідницький прототип'
            f'{(" " + esc(version)) if version else ""}</span></div>'
            f'<div class="kg-who"><span class="r kg-mode">{esc(mode)}</span><span>Змодельована роль: <b>{esc(user_name)}</b> · '
            f'{esc(role_label)}</span><a href="{profile_href}" target="_self">Змінити роль</a></div></div>')


def tabs(items, current):
    """items: [(key, label, icon, href)]"""
    return ('<div class="kg-tabs">' + "".join(
        f'<a class="{"on" if k == current else ""}" href="{h}" target="_self">{icon(ic, 16)}{esc(lab)}</a>'
        for k, lab, ic, h in items) + "</div>")


SHORT = {"analytics": "Аналітика", "manager": "Кабінет", "approval": "Затвердження", "record": "Досвід", "kb": "Знання",
         "mytasks": "Завдання", "review": "Перевірка", "draft": "Проєкти", "ask": "ШІ", "demo": "Демо"}


def mobile_nav(items, current):
    return ('<div class="kg-nav">' + "".join(
        f'<a class="{"on" if k == current else ""}" href="{h}" target="_self">{icon(ic, 20)}<br>{esc(SHORT.get(k, lab))}</a>'
        for k, lab, ic, h in items[:5]) + "</div>")


def page_head(title, subtitle=""):
    return f'<div class="kg-page"><h1>{esc(title)}</h1>' + (f"<p>{esc(subtitle)}</p>" if subtitle else "") + "</div>"


def pill(text, kind="off"):
    return f'<span class="kg-pill {kind}">{esc(text)}</span>'


def section(text):
    return f'<div class="kg-section">{esc(text)}</div>'


def tile(href, ic, title, sub, big=False):
    return (f'<a class="kg-card{" kg-big" if big else ""}" href="{href}" target="_self"><div class="ic">{icon(ic, 20)}</div>'
            f'<div class="ct">{esc(title)}</div><div class="cs">{esc(sub)}</div></a>')


def steps(labels, current):
    """Індикатор етапів: current - номер поточного етапу (1..n); попередні позначено як виконані."""
    out = []
    for i, lab in enumerate(labels, 1):
        cls = "done" if i < current else ("cur" if i == current else "")
        mark = icon("check", 12, "#fff") if i < current else str(i)
        out.append(f'<div class="kg-step {cls}"><span class="n">{mark}</span><span>{esc(lab)}</span></div>')
    return '<div class="kg-steps">' + "".join(out) + "</div>"


WORKFLOW = ["Фіксація досвіду", "Проєкт картки ШІ", "Фахова перевірка", "Затвердження власником", "У базі знань"]


def workflow_stage(rec, expert_verified=False) -> int:
    """Етап запису для індикатора: 2 - проєкт, 3 - на перевірці, 4 - чекає власника, 5 - чинний."""
    if rec is None:
        return 1
    if rec["state"] == "archived":
        return 5
    if rec["state"] == "review" and expert_verified:
        return 4
    if rec["state"] in ("review", "revision"):
        return 3
    if rec["current_version"] is not None:
        return 5
    return 2


def status_pill(rec, expert_verified=False):
    if rec["state"] == "archived":
        return pill("Архів", "off")
    if rec["current_version"] is not None and rec["state"] == "approved":
        return pill("Затверджено", "ok")
    if rec["state"] == "review" and expert_verified:
        return pill("Чекає власника процесу", "wait")
    if rec["state"] in ("review", "revision"):
        return pill("На фаховій перевірці", "wait")
    return pill("Проєкт ШІ · не перевірено", "ai")


# ------------------------------------------------------------------ адаптивні таблиці і смуги (переносять текст на телефоні)
TABLE_CSS = f"""
<style>
.kg-table {{ width:100%; border-collapse:collapse; font-size:.88rem; margin: 4px 0 12px 0; }}
.kg-table th {{ text-align:left; font-weight:600; color:{MUTED}; font-size:.78rem; border-bottom:1px solid {LINE};
  padding:7px 8px; background:{SOFT}; }}
.kg-table td {{ border-bottom:1px solid #EEF2F6; padding:7px 8px; vertical-align:top; color:{INK}; overflow-wrap:break-word; word-break:normal; }}
.kg-table td.n, .kg-table th.n {{ text-align:right; white-space:nowrap; }}
.kg-table tr.hl td {{ background:#EEF2F7; font-weight:600; }}
.kg-tablewrap {{ border:1px solid {LINE}; border-radius:10px; overflow:hidden; }}
.kg-bars {{ margin: 4px 0 12px 0; }}
.kg-bar {{ margin: 0 0 10px 0; }}
.kg-bar .bl {{ display:flex; justify-content:space-between; gap:10px; font-size:.86rem; color:{INK}; margin-bottom:3px; }}
.kg-bar .bl span.v {{ color:{MUTED}; white-space:nowrap; }}
.kg-bar .bs {{ font-size:.78rem; color:{MUTED}; margin-top:3px; }}
.kg-bar .bt {{ position:relative; height:10px; background:#F1F5F9; border-radius:5px; }}
.kg-bar .bf {{ position:absolute; left:0; top:0; bottom:0; border-radius:5px; }}
.kg-bar .bm {{ position:absolute; top:-3px; bottom:-3px; width:2px; background:{INK}; }}
.kg-legend {{ display:flex; gap:14px; flex-wrap:wrap; font-size:.78rem; color:{MUTED}; margin: 2px 0 10px 0; }}
.kg-legend i {{ display:inline-block; width:10px; height:10px; border-radius:2px; margin-right:5px; vertical-align:-1px; }}
@media (max-width: 760px) {{ .kg-table {{ font-size:.8rem; }} .kg-table th, .kg-table td {{ padding:6px 5px; }} }}
</style>
"""


def table(columns, rows, numeric=(), highlight=None):
    """HTML-таблиця з переносом тексту. columns: назви; rows: списки значень; numeric: індекси числових стовпців;
    highlight: індекс рядка для виділення."""
    head = "".join(f'<th class="{"n" if i in numeric else ""}">{esc(c)}</th>' for i, c in enumerate(columns))
    body = "".join(
        f'<tr class="{"hl" if r == highlight else ""}">' + "".join(
            f'<td class="{"n" if i in numeric else ""}">{esc(v)}</td>' for i, v in enumerate(row)) + "</tr>"
        for r, row in enumerate(rows))
    return f'<div class="kg-tablewrap"><table class="kg-table"><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def bars(items, vmax, legend=None):
    """Горизонтальні смуги: items - словники label, value, text, color, marker (необов’язково, у тих самих одиницях)."""
    vmax = vmax or 1
    out = []
    for it in items:
        w = max(0.0, min(100.0, 100 * it["value"] / vmax))
        mk = (f'<span class="bm" style="left:{max(0.0, min(99.5, 100 * it["marker"] / vmax)):.2f}%"></span>'
              if it.get("marker") is not None else "")
        sub = f'<div class="bs">{esc(it["sub"])}</div>' if it.get("sub") else ""
        out.append(f'<div class="kg-bar"><div class="bl"><span>{esc(it["label"])}</span><span class="v">{esc(it["text"])}'
                   f'</span></div><div class="bt"><span class="bf" style="width:{w:.2f}%;background:{it.get("color", NAVY)}">'
                   f'</span>{mk}</div>{sub}</div>')
    lg = ""
    if legend:
        lg = '<div class="kg-legend">' + "".join(
            f'<span><i style="background:{c};{"width:2px;height:12px;border-radius:0" if k == "marker" else ""}"></i>{esc(t)}</span>'
            for k, t, c in legend) + "</div>"
    return '<div class="kg-bars">' + "".join(out) + "</div>" + lg


# ------------------------------------------------------------------ повідомлення правил механізму українською
_ACTIONS = {"view_draft": "перегляд проєкту", "review": "фахова перевірка", "publish": "публікація",
            "owner_approve": "затвердження власником процесу", "start_revision": "створення нової версії",
            "archive": "архівування", "send_to_review": "передача на перевірку", "edit_draft": "редагування проєкту",
            "view_approved": "перегляд запису", "search": "пошук", "submit": "подання досвіду",
            "assign_task": "доручення", "deactivate_user": "деактивація працівника", "view_dashboard": "панель керівника",
            "view_audit": "журнал", "history": "історія запису", "resolve_qr": "відкриття за QR-кодом",
            "decide_recommendation": "рішення щодо рекомендації", "ask_assistant": "запит до помічника",
            "generate_recommendations": "підготовка рекомендацій", "create_measure": "захід удосконалення",
            "approve": "затвердження", "ai_structure": "структурування"}
_ROLES = {"manager": "керівник", "employee": "працівник", "reviewer": "фахівець з перевірки",
          "coordinator": "координатор знань", "system": "система"}
_REASONS = [
    (r"role (\w+) not permitted", lambda m: f"роль \"{_ROLES.get(m.group(1), m.group(1))}\" не має такого права"),
    (r"user deactivated", "обліковий запис деактивовано"),
    (r"unknown user", "невідомий користувач"),
    (r"reviewer cannot review own record", "фахівець не може перевіряти власний запис"),
    (r"record not in review.*", "запис не перебуває на фаховій перевірці"),
    (r"version already verified; waiting for the process owner", "версію вже перевірено, вона чекає рішення власника процесу"),
    (r"only the process owner may approve", "затверджувати може лише власник процесу"),
    (r"only the process owner may publish", "публікувати може лише власник процесу"),
    (r"author cannot approve own record", "автор не може затверджувати власний запис"),
    (r"expert review of the latest version is missing", "остання версія ще не пройшла фахову перевірку"),
    (r"archived record cannot .*", "архівований запис не можна повернути до використання"),
    (r"version already current; repeated publication blocked", "версія вже чинна, повторна публікація заблокована"),
    (r"publication requires expert review and process owner approval",
     "публікація можлива лише після фахової перевірки і затвердження власником процесу"),
    (r"publication without completed review is blocked", "публікацію без завершеної перевірки заблоковано"),
    (r"no access to the approved version", "немає доступу до затвердженої версії"),
    (r"no approved version.*", "затвердженої версії немає: проєкт ШІ недоступний до перевірки"),
    (r"access level \w+", "рівень доступу запису не дозволяє перегляд"),
    (r"not the assignee of the task", "доручення призначене іншому працівнику"),
    (r"assignee deactivated", "виконавця деактивовано"),
    (r"no access", "немає доступу"),
    (r"archived", "запис архівовано"),
    (r"unknown record.*", "запис не знайдено"),
    (r"unknown QR token", "QR-код не розпізнано"),
    (r"unknown (task|submission|version|recommendation).*", "об’єкт не знайдено"),
    (r"decision already recorded for this version", "рішення щодо цієї версії вже ухвалено"),
    (r"record already archived", "запис уже архівовано"),
    (r"use start_revision to change an approved version", "затверджену версію змінюють лише через нову версію"),
    (r"record has no approved version", "запис не має затвердженої версії"),
    (r"already decided", "рішення вже ухвалено"),
    (r"justification required", "потрібне обґрунтування рішення"),
    (r"recommendation must be based on approved records", "рекомендація має спиратися на затверджені записи"),
    (r"empty submission", "подання порожнє"),
    (r"checklist incomplete or invalid.*", "контрольний перелік заповнено не повністю"),
]


def explain(err) -> str:
    """Повідомлення ядра (англійською, для журналу) - зрозумілою українською для користувача."""
    import re
    msg = str(err)
    m = re.match(r"^(\w+) denied for [^:]+: (.*)$", msg)
    action, reason = (m.group(1), m.group(2)) if m else (None, msg)
    uk = reason
    for pat, rep in _REASONS:
        mm = re.fullmatch(pat, reason.strip())
        if mm:
            uk = rep(mm) if callable(rep) else rep
            break
    return (f"{_ACTIONS.get(action, action)}: {uk}" if action else uk)
