"""Markdown summary of one run (results/<run>/REPORT.md and results/LATEST.md)."""
from __future__ import annotations


def f(x, nd=3):
    if x is None:
        return "-"
    if isinstance(x, bool):
        return "так" if x else "ні"
    if isinstance(x, float):
        return f"{x:.{nd}f}"
    return str(x)


def table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    for r in rows:
        out.append("| " + " | ".join(f(x) for x in r) + " |")
    return "\n".join(out)


def render(summary, env, run_dir) -> str:
    m = summary["metrics"]
    L = [f"# Knowledge Guardian: результати прогону {summary['run_id']} (набір {summary['split']})", "",
         "Усі вхідні дані синтетичні: їх написано для цього дослідження, імена, підрозділи й обладнання вигадані. "
         "Медіаматеріали синтезовано: мовлення macOS TTS (голос Lesya) і схематичні слайди, а не записи людей чи робочих місць. "
         "Результати є вимірюваннями локального дослідницького прототипу в контрольованому середовищі і нічого не говорять "
         "про продуктивність працівників чи підприємств. Людей до експериментів не залучали; рішення фахівця з перевірки "
         "і керівника в експерименті D змодельовано. Жодні результати не стосуються будь-якої компанії.", "",
         f"Загальний час прогону: {f(summary['total_runtime_seconds'], 0)} с; викликів мовної моделі: {summary['llm_calls']}; "
         f"обладнання: {env.get('cpu')}, {int(env.get('memory_bytes') or 0) // 2**30} ГБ RAM, macOS {env.get('macos')}.", "",
         "Моделі: " + ", ".join(f"{k} `{v.get('repo_id', v.get('model'))}`" + (f" @ `{v['revision']}`" if v.get('revision') else "")
                                for k, v in env["settings"].items() if isinstance(v, dict) and k in ("llm", "embeddings", "asr")), "",
         "## Стан кроків", "", table(["крок", "стан", "секунд"],
                                     [[k, v if isinstance(v, str) else v["status"], None if isinstance(v, str) else v.get("seconds")]
                                      for k, v in summary["status"].items()]), ""]
    a = m.get("A_structuring")
    if a:
        L += ["## A. Структурування розповідей (мовна модель)", "", table(["показник", "значення"], [
            ["випадків", a["n_cases"]], ["повнота полів (середня)", a["completeness_mean"]],
            ["частка проєктів з усіма 7 полями", a["completeness_full_share"]],
            *[[f"повнота відтворення {k} (мікро, у своєму полі)", v["micro_recall"]] for k, v in a["fields"].items()],
            ["повнота змісту в будь-якому полі (мікро)", a["lenient_content_micro_recall"]],
            ["збереження невизначеності причин", a["uncertainty"]["preservation_rate"]],
            ["невизначені причини: збережено / подано як підтверджені / не знайдено",
             f"{a['uncertainty']['preserved']} / {a['uncertainty']['violated']} / {a['uncertainty']['unmatched']}"],
            ["частка заборонених тверджень (пунктів)", a["forbidden_claim_rate"]],
            ["частка випадків із забороненим твердженням", a["cases_with_forbidden_claim_share"]],
            ["нові конкретні позначення на випадок (середнє)", a["novel_specifics_mean_count"]],
            ["частка випадків без нових конкретних позначень", a["cases_without_novel_specifics_share"]],
            ["виявлення відсутніх відомостей (мікро)", a["missing_information_micro_recall"]],
            ["секунд на випадок (середнє / медіана / максимум)",
             f"{a['timing_seconds_per_case']['mean']:.1f} / {a['timing_seconds_per_case']['median']:.1f} / {a['timing_seconds_per_case']['max']:.1f}"],
            ["розбір JSON", a["parse_status_counts"]], ["обрізаних відповідей", a["truncated_outputs"]]]), ""]
    r = m.get("A_review_support")
    if r:
        L += ["## A2. Підтримка фахівця з перевірки: внесені помилки", "", table(
            ["перевірка", "помилок", "виявлено", "частка виявлених", "хибних тривог на правильних", "частка хибних тривог", "збалансована точність"],
            [[k, r[k]["n"], r[k]["detected"], r[k]["detection_rate"], r[k]["false_alarms"], r[k]["false_alarm_rate"],
              r[k]["balanced_accuracy"]] for k in ("llm", "rules", "combined")]), "",
              "Виявлення за типом помилки (поєднана перевірка): " + ", ".join(f"{t} {v['detected']}/{v['n']}" for t, v in r["combined"]["by_type"].items()), ""]
    b = m.get("B_retrieval")
    if b:
        rows = []
        for meth in ("B1", "B2", "B3"):
            if meth in b:
                o = b[meth]["overall"]
                rows.append([meth, o["ranking"]["top1"], o["ranking"]["top3"], o["ranking"]["recall5"], o["ranking"]["mrr10"],
                             o["ranking"]["ndcg5"], o["end_to_end"]["top3"], b[meth]["abstention"]["precision"],
                             b[meth]["abstention"]["recall"], b[meth]["abstention"]["f1"], b[meth]["latency_ms"]["mean"]])
        L += ["## B. Пошук", "", "B1 ключові слова (FTS5 BM25 за вихідними текстами); B2 семантичний (multilingual-e5-base); B3 гібридний (RRF). "
              "Показники ранжування за запитами, що мають відповідь; наскрізний показник дорівнює 0, якщо система відмовилася.", "",
              table(["метод", "top-1", "top-3", "Recall@5", "MRR@10", "nDCG@5", "top-3 наскрізно", "відмова P", "відмова R",
                     "відмова F1", "затримка, мс"], rows), ""]
        types = sorted({t for meth in ("B1", "B2", "B3") if meth in b for t in b[meth]["by_type"]})
        rows = []
        for t in types:
            row = [t]
            for meth in ("B1", "B2", "B3"):
                bt = b[meth]["by_type"].get(t, {})
                row.append((bt.get("ranking") or {}).get("top3") if bt.get("ranking") else bt.get("abstention_correct_rate"))
            rows.append(row)
        L += ["Top-3 за типом запиту (для запитів без відповіді: частка правильних відмов):", "",
              table(["тип", "B1", "B2", "B3"], rows), ""]
    c = m.get("C_media")
    if c:
        rows = []
        for v in ("clean", "noisy"):
            for kind in ("audio", "video", "all"):
                x = c[v][kind]
                rows.append([v, kind, x["n"], x["wer_micro"], x["stage_coverage_mean"], x["keyframe_correctness_mean"],
                             x["materials_completeness_mean"]])
        L += ["## C. Аудіо і відео (синтетичні матеріали TTS)", "", table(
            ["звук", "вид", "n", "WER (мікро)", "охоплення етапів", "правильність ключових кадрів", "повнота матеріалів"], rows), "",
              table(["показник", "чистий", "із шумом"], [
                  ["знайдені межі етапів, сегментація мовною моделлю", c["clean"]["boundary_recall_llm_mean"], c["noisy"]["boundary_recall_llm_mean"]],
                  ["знайдені межі етапів, за паузами", c["clean"]["boundary_recall_pause_mean"], c["noisy"]["boundary_recall_pause_mean"]],
                  ["охоплення етапів, за паузами", c["clean"]["pause_stage_coverage_mean"], c["noisy"]["pause_stage_coverage_mean"]],
                  ["ключовий кадр показує правильний слайд", c["clean"]["keyframe_slide_identity_mean"], c["noisy"]["keyframe_slide_identity_mean"]],
                  ["частка медіа з усіма коректними файлами", c["clean"]["artifacts_all_ok_share"], c["noisy"]["artifacts_all_ok_share"]],
                  ["коефіцієнт реального часу розпізнавання", c["clean"]["asr_realtime_factor_mean"], c["noisy"]["asr_realtime_factor_mean"]]]), ""]
    d = m.get("D_workflow")
    if d:
        L += ["## D. Перевірки управлінського процесу", "", f"Успішно {d['passed']} з {d['n_checks']} перевірок.", "",
              table(["сценарій", "перевірок", "успішно"], [[k, v["n"], v["passed"]] for k, v in d["by_scenario"].items()]), ""]
        if d["failed"]:
            L += ["Неуспішні перевірки:", ""] + [f"- {x['check_id']}: {x['description']} (спостережено: {str(x['observed'])[:200]})" for x in d["failed"]] + [""]
    e = m.get("E_assistant")
    if e:
        L += ["## E. Помічник працівника (без участі людей)", "", table(["показник", "значення"], [
            ["завдань / з відповіддю / відповідей надано", f"{e['n']} / {e['n_answerable']} / {e['n_answers_given']}"],
            ["охоплення ключових пунктів (середнє)", e["key_point_coverage_mean"]], ["охоплення ключових пунктів (мікро)", e["key_point_micro_coverage"]],
            ["посилання на обов'язкові джерела (середнє)", e["required_source_attribution_mean"]],
            ["частка відповідей з прийнятним джерелом", e["any_acceptable_source_rate"]],
            ["точність посилань (середня)", e["citation_precision_mean"]],
            ["частка відповідей із забороненою порадою", e["forbidden_advice_rate"]],
            ["частка відповідей без нових конкретних позначень", e["answers_without_novel_specifics_share"]],
            ["частка правильних рішень щодо відмови", e["abstention_correct_rate"]], ["F1 відмови", e["abstention"]["f1"]],
            ["секунд машинного часу на завдання (середнє)", e["seconds_per_task"]["mean"]]]), "",
              "Охоплення ключових пунктів за сценаріями: " + ", ".join(f"{k} {f(v['key_point_coverage_mean'])}" for k, v in e["by_scenario"].items()), ""]
    fm = m.get("F_comparison")
    if fm:
        L += ["## F. Звичайне і підтримане ШІ управління знаннями (однакові входи, лише автоматично виконувані показники)", "",
              "F1 звичайне сховище документів і пошук за ключовими словами (відповідь - найкращий уривок); F2 структуроване "
              "управління знаннями без генеративного ШІ (поля за правилами, метадані, BM25 з вагами полів); F3 Knowledge Guardian "
              "(структурування мовною моделлю, гібридний пошук, відповіді з посиланнями). Машинний час не є робочим часом працівника.", ""]
        rows = []
        for block, keys in (("structuring", ["completeness_mean", "lenient_content_micro_recall", "missing_information_micro_recall",
                                             "uncertainty_preservation_rate", "forbidden_claim_rate", "novel_specifics_mean_count"]),
                            ("retrieval", ["top1", "top3", "mrr10", "ndcg5", "abstention_f1", "latency_ms_mean"]),
                            ("assistant", ["key_point_coverage_mean", "required_source_attribution_mean", "forbidden_advice_rate",
                                           "answers_without_novel_specifics_share", "abstention_correct_rate"])):
            for k in keys:
                rows.append([block, k] + [fm[a][block].get(k) for a in ("F1", "F2", "F3")])
        for a in ("F1", "F2", "F3"):
            pass
        L += [table(["блок", "показник", "F1", "F2", "F3"], rows), "",
              "Машинний час, с: " + "; ".join(f"{a}: " + ", ".join(f"{k} {f(v, 3)}" for k, v in fm[a]["machine_seconds"].items())
                                               for a in ("F1", "F2", "F3")), ""]
    L += ["## Файли", "", f"Сирі вхідні і вихідні дані, запити до моделі, налаштування, журнали і згенеровані матеріали: `{run_dir}`.", ""]
    return "\n".join(L)
