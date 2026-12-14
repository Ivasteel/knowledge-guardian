"""Merge the eval blocks, renumber query/task/error ids and write datasets/eval/*.jsonl."""
import sys
sys.path.insert(0, "<TMP>/kg")
import eval_ita, eval_itb, eval_fm, eval_x  # noqa: E402
from kgw import write_split, ROOT  # noqa: E402

ORDER = [f"IT-{i:02d}" for i in range(1, 19)] + [f"FOOD-{i:02d}" for i in range(1, 7)] + \
        [f"MET-{i:02d}" for i in range(1, 7)]
pos = {c: i for i, c in enumerate(ORDER)}

cases = sorted(eval_ita.CASES + eval_itb.CASES + eval_fm.CASES, key=lambda c: pos[c["case_id"]])

queries = eval_ita.QUERIES + eval_itb.QUERIES + eval_fm.QUERIES + eval_x.QUERIES
qmap = {}
for i, q in enumerate(queries, 1):
    qmap[q["query_id"]] = f"Q{i:03d}"
    q["query_id"] = qmap[q["query_id"]]

tasks = eval_ita.TASKS + eval_itb.TASKS + eval_fm.TASKS + eval_x.TASKS
tmap = {}
for i, t in enumerate(tasks, 1):
    tmap[t["task_id"]] = f"T{i:02d}"
    t["task_id"] = tmap[t["task_id"]]

errors = sorted(eval_ita.ERRORS + eval_itb.ERRORS + eval_fm.ERRORS, key=lambda e: pos[e["case_id"]])
for i, e in enumerate(errors, 1):
    e["error_id"] = f"E{i:02d}"

mo = {"MV01": 0, "MV02": 1, "MV03": 2, "MA01": 3, "MA02": 4, "MA03": 5}
media = sorted(eval_ita.MEDIA + eval_itb.MEDIA + eval_fm.MEDIA, key=lambda m: mo[m["media_id"]])

if __name__ == "__main__":
    write_split(ROOT / "eval", cases, queries, tasks, media, errors)
    with open("<TMP>/kg/id_map.txt", "w", encoding="utf-8") as fh:
        for k, v in list(qmap.items()) + list(tmap.items()):
            fh.write(f"{k}\t{v}\n")
    print("eval written:", len(cases), len(queries), len(tasks), len(media), len(errors))
