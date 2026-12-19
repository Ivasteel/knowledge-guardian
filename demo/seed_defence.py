# -*- coding: utf-8 -*-
"""Окрема одноразова база демонстрації для захисту (версія 1.1): умовне металообробне підприємство Б.

Запуск: "$KG_VENV/bin/python" -I demo/seed_defence.py      (викликає ./run_demo.sh --defence [--reset])
Створює лише demo/state_defence/ (позначка .disposable). Дослідницька демонстраційна база demo/state/ і бази
оцінювального прогону results/ не відкриваються і не змінюються. Усі особи, процеси, знання й записи синтетичні:
імена умовні, бали і ймовірності - ілюстративні значення розділу 3 дисертації, записи бази знань - демонстраційні
приклади без моделі. Сценарій: нетипова несправність гідравлічного преса, яку фіксують під час демонстрації.
"""
from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))
from kg.maintenance import check_disposable_dir, remove_disposable_dir, write_marker  # noqa: E402
from kg.management import ManagedKnowledgeGuardian, seed_reference_enterprise_b  # noqa: E402
from kg.workflow import CHECKLIST  # noqa: E402

STATE = Path(os.environ.get("KG_DEFENCE_STATE") or ROOT / "demo" / "state_defence").absolute()
try:   # розташування перевіряється до будь-якої дії (канонічний шлях, символьні посилання, захищені теки)
    check_disposable_dir(STATE, require_marker=False)
except PermissionError as e:
    sys.exit(f"Недозволена тека для одноразової бази: {e}")
DB = STATE / "kg_defence.sqlite"
ASSETS = ROOT / "demo" / "defence_assets"
DEPT = "Механічна дільниця"
YES = {k: "так" for k in CHECKLIST}
SEED_MODEL = {"model_id": "синтетичний демонстраційний приклад (без моделі)", "revision": "-"}

USERS = [
    ("mgr_b", "Олена Ткаченко (умовна), керівник механічної дільниці, власник процесу", "manager", DEPT),
    ("rev_b", "Андрій Лисенко (умовний), головний механік, фахівець з перевірки", "reviewer", DEPT),
    ("coord_b", "Наталія Бондар (умовна), координатор знань", "coordinator", None),
    ("w_press", "Петро Коваль (умовний), наладник пресового обладнання", "employee", DEPT),
    ("w_cnc", "Сергій Шевчук (умовний), оператор верстатів з ЧПК", "employee", DEPT),
    ("w_new", "Ігор Мельник (умовний), новий слюсар-ремонтник", "employee", DEPT),
]
HOLDERS = {
    1: [("Сергій Шевчук (умовний)", "w_cnc"), ("Віктор Гнатюк (умовний)", None)],
    2: [("Петро Коваль (умовний)", "w_press")],
    3: [("Микола Савчук (умовний)", None), ("Олег Іванців (умовний)", None), ("Юрій Дячук (умовний)", None)],
    4: [("Тетяна Козак (умовна)", None), ("Василь Олійник (умовний)", None)],
    5: [("Сергій Шевчук (умовний)", "w_cnc")],
    6: [],
}
CARDS = [
    ("P-B4", "Перевірка рівня і стану гідравлічної оливи преса", ["Гідравлічний прес"], "w_press", None,
     {"summary": "Щозмінна перевірка рівня, кольору і спінювання оливи в баку гідравлічного преса перед пуском.",
      "facts": ["Рівень оливи має бути між позначками мінімум і максимум на оглядовому склі",
                "Спінена або каламутна олива свідчить про повітря або воду в системі"],
      "causes": [], "actions": ["Зупинити прес і заблокувати пуск", "Перевірити рівень на оглядовому склі",
                                "Оглянути колір і піну", "Записати результат у журнал зміни"],
      "outcomes": ["Прес допускається до роботи лише за нормального рівня і стану оливи"],
      "recommendations": ["Не запускати прес, якщо олива спінена; повідомити головного механіка"]}),
    ("P-B4", "Заміна фільтра гідросистеми преса", ["Гідравлічний прес"], "w_press", None,
     {"summary": "Порядок заміни фільтроелемента зливної лінії гідросистеми преса.",
      "facts": ["Фільтр замінюють за графіком планово-попереджувального ремонту або за сигналом датчика забруднення"],
      "causes": [], "actions": ["Зупинити прес, скинути тиск у системі", "Замінити фільтроелемент",
                                "Перевірити ущільнення кришки фільтра", "Долити оливу до позначки і прокачати систему"],
      "outcomes": ["Після заміни тиск у системі стабільний"],
      "recommendations": ["Після заміни перевірити рівень оливи через одну зміну"]}),
    ("P-B1", "Налагодження верстата з ЧПК після заміни інструмента", ["Верстат з ЧПК"], "w_cnc", "K-B1",
     {"summary": "Прив’язка нового інструмента і пробна обробка після заміни різця на верстаті з ЧПК.",
      "facts": ["Після заміни інструмента змінюється вильот, тому корекції треба виміряти заново"],
      "causes": [], "actions": ["Виміряти вильот інструмента", "Внести корекцію в таблицю інструментів",
                                "Виконати пробний прохід на зниженій подачі", "Перевірити першу деталь"],
      "outcomes": ["Перша деталь відповідає кресленню"], "recommendations": ["Не пропускати пробний прохід"]}),
    ("P-B3", "Вимірювання геометрії деталі на координатно-вимірювальній машині", ["Координатно-вимірювальна машина"],
     "w_cnc", "K-B4",
     {"summary": "Порядок базування деталі і вибору програми вимірювання на координатно-вимірювальній машині.",
      "facts": ["Похибка базування впливає на результат більше, ніж похибка самої машини"],
      "causes": [], "actions": ["Очистити деталь і стіл", "Базувати деталь за трьома площинами",
                                "Запустити програму вимірювання за кодом деталі", "Зберегти протокол"],
      "outcomes": ["Протокол вимірювання збережено"], "recommendations": ["Перед зміною програми звірити код деталі"]}),
]


def reset_state():
    if STATE.exists() or STATE.is_symlink():
        try:
            remove_disposable_dir(STATE)
        except PermissionError as e:
            sys.exit(f"Скидання скасовано: {e}")
    STATE.mkdir(parents=True)
    write_marker(STATE, "Одноразова демонстраційна база для захисту; можна скинути: ./run_demo.sh --defence --reset\n")


def seed():
    reset_state()
    kg = ManagedKnowledgeGuardian(DB)
    for uid, name, role, dept in USERS:
        kg.add_user(uid, name, role, dept)
    seed_reference_enterprise_b(kg, {DEPT: "mgr_b"}, HOLDERS, DEPT)
    procs = {p["process_id"]: p["name"] for p in kg.processes("mgr_b")}
    for pid, title, eq, author, kid, content in CARDS:
        t = kg.assign_task("mgr_b", author, title, kind="instruction", department=DEPT, project=procs[pid],
                           description="Демонстраційний приклад" + (f" [{kid}]" if kid else ""))
        s = kg.submit(author, t, "text", content["summary"] + " " + " ".join(content["actions"]),
                      source_case_id="DEMO-DEFENCE-SEED")
        rid = kg.create_ai_draft(s, dict(content, missing_information=[], unsupported_conclusions=[],
                                         metadata={"equipment": eq, "technology": []}), {}, SEED_MODEL,
                                 access_level="public", title=title, kind="instruction")
        kg.send_to_review("coord_b", rid)
        kg.review("rev_b", rid, YES, "Демонстраційний приклад перевірено (синтетичні дані)")
        kg.owner_approve("mgr_b", rid, True, "Затверджено власником процесу (демонстрація)")
    kg.assign_task("mgr_b", "w_press", "Зафіксувати нетипову несправність гідравліки преса №6", kind="incident",
                   department=DEPT, project=procs["P-B4"], due_date="2027-01-15",
                   description="Після усунення несправності розповісти, що сталося і як розв’язано [K-B2]")
    (STATE / "media").mkdir()
    shutil.copy2(ASSETS / "press_voice.wav", STATE / "media" / "press_voice_synthetic.wav")
    kg.conn.close()
    print("Базу демонстрації для захисту створено:", DB)


if __name__ == "__main__":
    seed()
