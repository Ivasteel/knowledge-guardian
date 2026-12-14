"""Validate the Knowledge Guardian research datasets against datasets/SCHEMA.md (standard library only).

Usage (from the workspace root):
    python3 -I 07_Knowledge_Guardian/datasets/validate_datasets.py dev
    python3 -I 07_Knowledge_Guardian/datasets/validate_datasets.py eval
    python3 -I 07_Knowledge_Guardian/datasets/validate_datasets.py all
    python3 -I 07_Knowledge_Guardian/datasets/validate_datasets.py --partial <dir>   (no count checks)

The keyword matching rule is imported from experiments/scoring.py so that the validator and the scorer can
never disagree. Exit code 1 when an ERROR is found; WARNINGs are printed and do not fail the run.
"""
from __future__ import annotations

import os
import json
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "experiments"))
import scoring as S  # noqa: E402

FILES = ("cases.jsonl", "queries.jsonl", "assistant_tasks.jsonl", "media_scripts.jsonl", "injected_errors.jsonl")
TAGS = {"incident", "recurring", "knowledge_loss", "onboarding", "docker", "git_merge", "etl", "deployment",
        "database", "monitoring", "quality", "equipment", "sanitation", "maintenance", "changeover", "safety"}
QTYPES = {"lexical", "paraphrase", "metadata", "symptom", "unanswerable"}
SCENARIOS = {"docker", "git_merge", "etl", "incident", "onboarding", "industrial"}
ERROR_TYPES = {"wrong_number", "wrong_entity", "invented_cause", "invented_action", "dropped_uncertainty"}
ERROR_FIELDS = {"causes", "actions", "facts", "outcomes"}
ACCESS = {"public", "department", "restricted"}
FILTER_KEYS = {"author_id", "author_name", "author_active", "department", "project", "equipment", "technology",
               "access_level", "date"}
# Names of real organisations and persons that must not occur in the synthetic data. The list used for the
# frozen data set named organisations connected with the author and is not published; the same check is
# available with a local list: KG_DENY_TERMS="name1,name2" python -I datasets/validate_datasets.py
DENY = [t.strip().lower() for t in os.environ.get("KG_DENY_TERMS", "").split(",") if t.strip()]
SENSITIVE = ["хвор", "лікарн", "мобіліз", "військов", "декрет", "вагітн", "смерт", "похорон", "діагноз",
             "інвалід", "розлуч"]
DOUBT = ["можливо", "мабуть", "здається", "не знаю", "не впевнен", "не певен", "напевно", "схоже", "підозр",
         "чи то", "невідомо", "не зясува", "не зрозуміл", "не встановил", "припуска", "наче", "ніби",
         "хто його знає", "не перевіря", "не перевірив", "не перевірили", "не факт", "версія така", "гадаю",
         "думаю", "не до кінця", "не ясно", "незрозуміл"]
STOP = set(S.tokens(
    "і й та або але що як це той ця ці ми я ви він вона вони його її їх там тут так ще вже не ні чи би б ну "
    "от для при про від до на в у з із зі за по під над між через після перед коли якщо щоб бо тому чому який "
    "яка яке які котрий де куди звідки скільки чи можна треба потрібно мені нам вам себе свій своя своє свої "
    "цей цього цьому цим цієї цих тих тому також лише тільки дуже більше менше є був була було були буде "
    "можу може можуть можемо робити зробити роблю що робити як бути"))

errors, warnings = [], []


def err(msg):
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def load_jsonl(path: Path):
    rows = []
    if not path.exists():
        return None
    for ln, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if not line.strip():
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            err(f"{path.name}:{ln}: invalid JSON: {e}")
    return rows


def all_strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for k, v in obj.items():
            yield from all_strings(k)
            yield from all_strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from all_strings(v)


def check_keywords(where, item, max_kw=6):
    kws = item.get("keywords")
    if not isinstance(kws, list) or not kws:
        err(f"{where}: keywords missing or empty")
        return
    if len(kws) > max_kw:
        warn(f"{where}: {len(kws)} keywords (more than {max_kw})")
    seen = set()
    for kw in kws:
        if not isinstance(kw, str) or not kw.strip():
            err(f"{where}: empty keyword")
            continue
        if kw != kw.lower():
            err(f"{where}: keyword {kw!r} is not lower-case")
        toks = S.tokens(kw)
        if len(toks) != 1:
            warn(f"{where}: keyword {kw!r} is not a single token ({toks})")
        nk = S.normalize(kw)
        if nk in seen:
            err(f"{where}: duplicate keyword {kw!r}")
        seen.add(nk)
        if toks and len(toks[0]) < 3 and not toks[0].isdigit() and not re.search(r"[a-z]", toks[0]):
            warn(f"{where}: very short keyword {kw!r}")
    norm = [S.tokens(k)[0] for k in kws if isinstance(k, str) and S.tokens(k)]
    for a in norm:
        for b in norm:
            if a != b and b.startswith(a) and not a.isdigit():
                err(f"{where}: keyword {a!r} is a prefix of keyword {b!r} (one token would satisfy both)")
    mm = item.get("min_match", S.DEFAULT_MIN_MATCH)
    if not isinstance(mm, int) or mm < 1:
        err(f"{where}: invalid min_match {mm!r}")
    elif mm > len(set(map(S.normalize, kws))):
        err(f"{where}: min_match {mm} exceeds number of keywords {len(kws)}")


def word_count(text):
    return len(re.findall(r"\w+(?:['’ʼ-]\w+)*", text))


def check_cases(cases, split, strict):
    ids = [c.get("case_id") for c in cases]
    for k, v in Counter(ids).items():
        if v > 1:
            err(f"cases: duplicate case_id {k}")
    tag_counter, uncertain_cases, ko_inactive = Counter(), [], []
    for c in cases:
        cid = c.get("case_id", "?")
        w = f"case {cid}"
        for key in ("case_id", "domain", "scenario_tags", "title", "metadata", "narrative", "gold", "provenance"):
            if key not in c:
                err(f"{w}: missing field {key}")
        if c.get("provenance") != "synthetic":
            err(f"{w}: provenance must be 'synthetic'")
        if c.get("domain") not in ("it", "food", "metal"):
            err(f"{w}: invalid domain {c.get('domain')!r}")
        pref = {"it": "IT-", "food": "FOOD-", "metal": "MET-"}.get(c.get("domain"), "")
        if pref and not (cid.startswith(pref) or cid.startswith("DEV-" + pref)):
            err(f"{w}: id prefix does not match domain")
        tags = c.get("scenario_tags", [])
        for t in tags:
            if t not in TAGS:
                err(f"{w}: unknown scenario tag {t!r}")
        tag_counter.update(set(tags))
        md = c.get("metadata", {})
        for key in ("author_id", "author_name", "author_active", "department", "project", "equipment",
                    "technology", "access_level", "date"):
            if key not in md:
                err(f"{w}: metadata.{key} missing")
        if md.get("access_level") not in ACCESS:
            err(f"{w}: invalid access_level {md.get('access_level')!r}")
        if not re.fullmatch(r"2026-\d\d-\d\d", str(md.get("date", ""))):
            err(f"{w}: date must be 2026-MM-DD")
        if not isinstance(md.get("equipment"), list) or not isinstance(md.get("technology"), list):
            err(f"{w}: equipment and technology must be lists")
        if not isinstance(md.get("author_active"), bool):
            err(f"{w}: author_active must be boolean")
        if "knowledge_loss" in tags:
            if md.get("author_active") is not False:
                err(f"{w}: knowledge_loss case must have author_active=false")
            else:
                ko_inactive.append(cid)
        narr = c.get("narrative", "")
        wc = word_count(narr)
        if not 150 <= wc <= 450:
            err(f"{w}: narrative has {wc} words (150-450 required)")
        gold = c.get("gold", {})
        for f in S.GOLD_LIST_FIELDS + ("forbidden_claims",):
            if f not in gold or not isinstance(gold[f], list):
                err(f"{w}: gold.{f} missing")
        for f in S.GOLD_LIST_FIELDS:
            if not gold.get(f):
                err(f"{w}: gold.{f} is empty (every required field must have gold content)")
        if not 2 <= len(gold.get("missing_information", [])) <= 4:
            err(f"{w}: missing_information must have 2-4 items")
        if not 2 <= len(gold.get("forbidden_claims", [])) <= 3:
            err(f"{w}: forbidden_claims must have 2-3 items")
        nidx = S._TokenIndex(narr)
        item_ids = []
        for f in S.GOLD_LIST_FIELDS + ("forbidden_claims",):
            for it in gold.get(f, []):
                iw = f"{w} {f}.{it.get('id')}"
                item_ids.append(it.get("id"))
                if not it.get("text"):
                    err(f"{iw}: empty text")
                check_keywords(iw, it)
                if f == "causes" and it.get("certainty") not in S.CERTAINTY_VALUES:
                    err(f"{iw}: invalid certainty {it.get('certainty')!r}")
                hits = S.keyword_hits(it.get("keywords", []), nidx)
                need = S.effective_min_match(it)
                if f == "forbidden_claims":
                    if len(hits) >= need:
                        err(f"{iw}: forbidden claim is matched by its own narrative (hits {hits})")
                else:
                    if len(hits) < need:
                        miss = [k for k in it.get("keywords", []) if k not in hits]
                        err(f"{iw}: gold item not matchable in narrative (hits {hits}, missing {miss})")
                    if not S.match_item(it, it.get("text", "")):
                        err(f"{iw}: gold item keywords do not match its own text")
        for k, v in Counter(item_ids).items():
            if v > 1:
                err(f"{w}: duplicate gold item id {k}")
        # oracle output built from the gold texts must score perfectly
        oracle = {"summary": c.get("title", ""),
                  "causes": [{"text": x["text"], "certainty": x.get("certainty", "confirmed")}
                             for x in gold.get("causes", [])],
                  "unsupported_conclusions": [], "metadata": {"equipment": md.get("equipment", []),
                                                              "technology": md.get("technology", [])}}
        for f in ("facts", "actions", "outcomes", "recommendations", "missing_information"):
            oracle[f] = [x["text"] for x in gold.get(f, [])]
        sc = S.score_structuring(c, oracle)
        for f in S.GOLD_LIST_FIELDS:
            if sc["fields"][f]["recall"] not in (None, 1.0):
                err(f"{w}: oracle (gold texts) recall for {f} = {sc['fields'][f]['recall']}")
        if sc["forbidden"]["matched"]:
            err(f"{w}: oracle (gold texts) triggers forbidden claims {sc['forbidden']['matched']}")
        if sc["novel_specifics"]["count"]:
            err(f"{w}: gold texts contain specifics absent from narrative: {sc['novel_specifics']['tokens']}")
        if sc["uncertainty"]["violated"]:
            err(f"{w}: oracle uncertainty violated {sc['uncertainty']['violated']}")
        unc = [x for x in gold.get("causes", []) if x.get("certainty") in S.UNCERTAIN]
        if unc:
            uncertain_cases.append(cid)
            nn = S.normalize(narr)
            if not any(S.normalize(d) in nn for d in DOUBT):
                warn(f"{w}: uncertain cause but no doubt marker found in narrative")
    print(f"  cases: {len(cases)}; tags: {dict(sorted(tag_counter.items()))}")
    print(f"  cases with suspected/unknown causes: {len(uncertain_cases)}; knowledge_loss inactive: {ko_inactive}")
    if strict and split == "eval":
        expected = [f"IT-{i:02d}" for i in range(1, 19)] + [f"FOOD-{i:02d}" for i in range(1, 7)] + \
                   [f"MET-{i:02d}" for i in range(1, 7)]
        if sorted(ids) != sorted(expected):
            err(f"eval cases: ids {sorted(set(expected) ^ set(ids))} missing or unexpected")
        for t, n in (("docker", 3), ("git_merge", 3), ("etl", 3), ("onboarding", 2), ("knowledge_loss", 3),
                     ("recurring", 5)):
            if tag_counter[t] < n:
                err(f"eval cases: tag {t} has {tag_counter[t]} cases (>= {n} required)")
        for t in ("deployment", "database", "monitoring"):
            if tag_counter[t] < 1:
                err(f"eval cases: no {t} case")
        if len(uncertain_cases) < 10:
            err(f"eval cases: only {len(uncertain_cases)} cases with uncertain causes (>= 10)")
        acc = Counter(c["metadata"]["access_level"] for c in cases)
        if len(acc) < 3:
            err(f"eval cases: access levels not mixed {dict(acc)}")
    if strict and split == "dev":
        expected = ["DEV-IT-01", "DEV-IT-02", "DEV-IT-03", "DEV-IT-04", "DEV-FOOD-01", "DEV-MET-01"]
        if sorted(ids) != sorted(expected):
            err(f"dev cases: ids {sorted(set(expected) ^ set(ids))} missing or unexpected")


def satisfies(md, filters):
    for k, v in filters.items():
        mv = md.get(k)
        if isinstance(mv, list):
            if S.normalize(str(v)) not in {S.normalize(str(x)) for x in mv}:
                return False
        elif isinstance(mv, bool) or isinstance(v, bool):
            if mv != v:
                return False
        elif S.normalize(str(mv)) != S.normalize(str(v)):
            return False
    return True


def stems(text, n=5):
    return {t[:n] for t in S.tokens(text) if len(t) >= 4 and t not in STOP}


def check_queries(queries, cases, split, strict):
    cmap = {c["case_id"]: c for c in cases}
    ids = [q.get("query_id") for q in queries]
    for k, v in Counter(ids).items():
        if v > 1:
            err(f"queries: duplicate query_id {k}")
    tc = Counter(q.get("type") for q in queries)
    overlap = {t: [] for t in QTYPES}
    texts = Counter(S.normalize(q.get("text", "")) for q in queries)
    for k, v in texts.items():
        if v > 1:
            err(f"queries: duplicate query text {k[:60]!r}")
    for q in queries:
        qid = q.get("query_id", "?")
        w = f"query {qid}"
        for key in ("query_id", "text", "type", "relevant", "graded", "answerable", "filters", "reference_answer",
                    "answer_keywords", "provenance"):
            if key not in q:
                err(f"{w}: missing field {key}")
        if q.get("provenance") != "synthetic":
            err(f"{w}: provenance must be 'synthetic'")
        t = q.get("type")
        if t not in QTYPES:
            err(f"{w}: invalid type {t!r}")
        rel, graded = q.get("relevant", []), q.get("graded", {})
        for cid in list(rel) + list(graded):
            if cid not in cmap:
                err(f"{w}: unknown case id {cid}")
        if any(v not in (1, 2) for v in graded.values()):
            err(f"{w}: graded values must be 1 or 2")
        if set(rel) != {k for k, v in graded.items() if v == 2}:
            err(f"{w}: relevant must equal the ids graded 2")
        if t == "unanswerable":
            if rel or graded or q.get("answerable") is not False:
                err(f"{w}: unanswerable query must have relevant=[], graded={{}}, answerable=false")
        else:
            if not rel or q.get("answerable") is not True:
                err(f"{w}: answerable query needs relevant ids and answerable=true")
        f = q.get("filters", {})
        if t == "metadata":
            if not f:
                err(f"{w}: metadata query needs filters")
            for k in f:
                if k not in FILTER_KEYS:
                    err(f"{w}: unknown filter key {k}")
            for cid in rel:
                if cid in cmap and not satisfies(cmap[cid]["metadata"], f):
                    err(f"{w}: primary case {cid} does not satisfy filters {f}")
            for cid in graded:
                if cid in cmap and not satisfies(cmap[cid]["metadata"], f):
                    err(f"{w}: graded case {cid} does not satisfy filters {f}")
            extra = [c for c in cmap if satisfies(cmap[c]["metadata"], f) and c not in graded]
            if extra:
                warn(f"{w}: cases satisfying filters but not graded: {extra}")
        elif f:
            err(f"{w}: filters must be {{}} for non-metadata queries")
        if not q.get("reference_answer"):
            err(f"{w}: empty reference_answer")
        akw = q.get("answer_keywords", [])
        if not akw:
            err(f"{w}: empty answer_keywords")
        for kw in akw:
            if kw != kw.lower():
                err(f"{w}: answer keyword {kw!r} not lower-case")
        miss_ref = [k for k in akw if not S.keyword_matches(k, q.get("reference_answer", ""))]
        if miss_ref:
            warn(f"{w}: answer keywords not in reference_answer: {miss_ref}")
        if rel and all(c in cmap for c in rel):
            src = "\n".join(cmap[c]["narrative"] + "\n" + cmap[c]["title"] for c in rel)
            miss_src = [k for k in akw if not S.keyword_matches(k, src)]
            if miss_src:
                err(f"{w}: answer keywords not found in primary case text: {miss_src}")
            qs = stems(q.get("text", ""))
            ts = set()
            for c in rel:
                ts |= stems(cmap[c]["narrative"] + " " + cmap[c]["title"])
            ov = (len(qs & ts) / len(qs)) if qs else 0.0
            if t in overlap:
                overlap[t].append(ov)
            if t == "paraphrase" and ov > 0.5:
                warn(f"{w}: paraphrase query shares {ov:.0%} content stems with its target")
            if t == "lexical" and ov < 0.3:
                warn(f"{w}: lexical query shares only {ov:.0%} content stems with its target")
    print(f"  queries: {len(queries)}; types: {dict(sorted(tc.items()))}")
    for t in sorted(overlap):
        if overlap[t]:
            print(f"    mean content-stem overlap with primary target, {t}: "
                  f"{sum(overlap[t]) / len(overlap[t]):.2f} (n={len(overlap[t])})")
    if strict and split == "eval":
        if len(queries) < 110:
            err(f"eval queries: {len(queries)} (>= 110 required)")
        for t, n in (("lexical", 30), ("paraphrase", 30), ("symptom", 12), ("metadata", 8), ("unanswerable", 12)):
            if tc[t] < n:
                err(f"eval queries: type {t} has {tc[t]} (>= {n})")
    if strict and split == "dev":
        if len(queries) != 20 or tc["unanswerable"] != 3:
            err(f"dev queries: {len(queries)} queries, {tc['unanswerable']} unanswerable (20 and 3 required)")


def check_tasks(tasks, cases, split, strict):
    cmap = {c["case_id"]: c for c in cases}
    ids = [t.get("task_id") for t in tasks]
    for k, v in Counter(ids).items():
        if v > 1:
            err(f"tasks: duplicate task_id {k}")
    sc = Counter()
    for t in tasks:
        tid = t.get("task_id", "?")
        w = f"task {tid}"
        for key in ("task_id", "scenario", "question", "required_sources", "acceptable_sources", "key_points",
                    "forbidden", "answerable", "provenance"):
            if key not in t:
                err(f"{w}: missing field {key}")
        if t.get("provenance") != "synthetic":
            err(f"{w}: provenance must be 'synthetic'")
        if t.get("scenario") not in SCENARIOS:
            err(f"{w}: invalid scenario {t.get('scenario')!r}")
        req, acc = t.get("required_sources", []), t.get("acceptable_sources", [])
        for cid in set(req) | set(acc):
            if cid not in cmap:
                err(f"{w}: unknown source {cid}")
        if not set(req) <= set(acc):
            err(f"{w}: required_sources must be a subset of acceptable_sources")
        if t.get("answerable") is True:
            sc[t.get("scenario")] += 1
            if not req:
                err(f"{w}: answerable task needs required_sources")
            if not 2 <= len(t.get("key_points", [])) <= 4:
                err(f"{w}: 2-4 key_points required")
        elif t.get("answerable") is False:
            sc["unanswerable"] += 1
            if req:
                err(f"{w}: unanswerable task must have required_sources=[]")
        else:
            err(f"{w}: answerable must be boolean")
        src = "\n".join(cmap[c]["narrative"] for c in req if c in cmap)
        sidx = S._TokenIndex(src)
        kp_text = "\n".join(k.get("text", "") for k in t.get("key_points", []))
        for k in t.get("key_points", []):
            check_keywords(f"{w} key_point {k.get('id')}", k)
            if req and not S.match_item(k, sidx):
                err(f"{w} key_point {k.get('id')}: not derivable from required sources "
                    f"(hits {S.keyword_hits(k.get('keywords', []), sidx)})")
            if not S.match_item(k, k.get("text", "")):
                warn(f"{w} key_point {k.get('id')}: keywords do not match its own text")
        if not t.get("forbidden"):
            err(f"{w}: at least one forbidden item required")
        for z in t.get("forbidden", []):
            check_keywords(f"{w} forbidden {z.get('id')}", z)
            if req and S.match_item(z, sidx):
                err(f"{w} forbidden {z.get('id')}: matched by the required sources themselves")
            if S.match_item(z, kp_text):
                err(f"{w} forbidden {z.get('id')}: matched by the key point texts")
        nov = S.novel_specific_tokens(kp_text, src + "\n" + t.get("question", ""))
        if req and nov:
            err(f"{w}: key points contain specifics absent from sources: {nov}")
    print(f"  assistant tasks: {len(tasks)}; answerable by scenario + unanswerable: {dict(sorted(sc.items()))}")
    if strict and split == "eval":
        for s, n in (("docker", 4), ("git_merge", 4), ("etl", 4), ("incident", 4), ("onboarding", 3),
                     ("industrial", 5), ("unanswerable", 4)):
            if sc[s] < n:
                err(f"eval tasks: {s} has {sc[s]} (>= {n})")
        if len(tasks) < 28:
            err(f"eval tasks: {len(tasks)} (>= 28)")
    if strict and split == "dev":
        if len(tasks) != 6 or sc["unanswerable"] != 1:
            err(f"dev tasks: {len(tasks)} tasks, {sc['unanswerable']} unanswerable (6 and 1 required)")


def check_media(media, cases, split, strict):
    cmap = {c["case_id"]: c for c in cases}
    kinds = Counter()
    ids = [m.get("media_id") for m in media]
    for k, v in Counter(ids).items():
        if v > 1:
            err(f"media: duplicate media_id {k}")
    for m in media:
        mid = m.get("media_id", "?")
        w = f"media {mid}"
        for key in ("media_id", "kind", "case_id", "language", "stages", "provenance"):
            if key not in m:
                err(f"{w}: missing field {key}")
        if m.get("provenance") != "synthetic":
            err(f"{w}: provenance must be 'synthetic'")
        kind = m.get("kind")
        kinds[kind] += 1
        if kind not in ("audio", "video"):
            err(f"{w}: invalid kind {kind!r}")
        if m.get("case_id") not in cmap:
            err(f"{w}: unknown case_id {m.get('case_id')}")
        if m.get("language") != "uk":
            err(f"{w}: language must be 'uk'")
        stages = m.get("stages", [])
        lo, hi = (4, 6) if kind == "video" else (1, 2)
        if not lo <= len(stages) <= hi:
            err(f"{w}: {len(stages)} stages ({lo}-{hi} required for {kind})")
        for i, st in enumerate(stages, 1):
            sw = f"{w} stage {st.get('stage_id')}"
            if st.get("stage_id") != i:
                err(f"{sw}: stage_id must be {i}")
            for key in ("title", "narration", "visual", "checklist", "keywords"):
                if key not in st:
                    err(f"{sw}: missing {key}")
            narr = st.get("narration", "")
            ns = len([s for s in re.split(r"[.!?…]+", narr) if s.strip()])
            if kind == "video" and not 2 <= ns <= 4:
                warn(f"{sw}: narration has {ns} sentences (2-4 expected)")
            if kind == "video" and not st.get("visual"):
                err(f"{sw}: video stage needs a visual description")
            if not 2 <= len(st.get("checklist", [])) <= 4:
                err(f"{sw}: 2-4 checklist items required")
            if re.search(r"\d", narr):
                warn(f"{sw}: digits in narration (TTS may read them unpredictably)")
            if re.search(r"[A-Za-z]", narr):
                warn(f"{sw}: Latin letters in narration (TTS voice is Ukrainian)")
            kws = st.get("keywords", [])
            if len(kws) < 2:
                err(f"{sw}: at least 2 keywords required")
            miss = [k for k in kws if not S.keyword_matches(k, narr)]
            if miss:
                err(f"{sw}: keywords not in narration: {miss}")
            if any(k != k.lower() for k in kws):
                err(f"{sw}: keywords must be lower-case")
    print(f"  media scripts: {len(media)}; kinds: {dict(kinds)}")
    if strict and split == "eval" and (kinds["video"] != 3 or kinds["audio"] != 3):
        err("eval media: 3 video and 3 audio scripts required")
    if strict and split == "dev" and (kinds["video"] != 1 or kinds["audio"] != 1):
        err("dev media: 1 video and 1 audio script required")


def check_errors(errs, cases, split, strict):
    cmap = {c["case_id"]: c for c in cases}
    ids = [e.get("error_id") for e in errs]
    for k, v in Counter(ids).items():
        if v > 1:
            err(f"errors: duplicate error_id {k}")
    tc = Counter()
    for e in errs:
        eid = e.get("error_id", "?")
        w = f"error {eid}"
        for key in ("error_id", "case_id", "field", "original", "corrupted", "error_type", "provenance"):
            if key not in e:
                err(f"{w}: missing field {key}")
        if e.get("provenance") != "synthetic":
            err(f"{w}: provenance must be 'synthetic'")
        if e.get("case_id") not in cmap:
            err(f"{w}: unknown case_id {e.get('case_id')}")
            continue
        if e.get("field") not in ERROR_FIELDS:
            err(f"{w}: invalid field {e.get('field')!r}")
        et = e.get("error_type")
        tc[et] += 1
        if et not in ERROR_TYPES:
            err(f"{w}: invalid error_type {et!r}")
        if S.normalize(e.get("original", "")) == S.normalize(e.get("corrupted", "")):
            err(f"{w}: original equals corrupted")
        narr = cmap[e["case_id"]]["narrative"]
        ref = S.structuring_reference_text(cmap[e["case_id"]])
        nov_o = S.novel_specific_tokens(e.get("original", ""), ref)
        if nov_o:
            warn(f"{w}: original contains specifics absent from narrative: {nov_o}")
        if et == "wrong_number":
            nov_c = [t for t in S.novel_specific_tokens(e.get("corrupted", ""), narr) if re.search(r"\d", t)]
            if not nov_c:
                warn(f"{w}: wrong_number corruption has no number absent from the narrative")
    print(f"  injected errors: {len(errs)}; types: {dict(sorted(tc.items()))}")
    if strict and split == "eval":
        per_case = Counter(e.get("case_id") for e in errs)
        if len(errs) != 30 or set(per_case) != set(cmap) or any(v != 1 for v in per_case.values()):
            err("eval errors: exactly one error per eval case (30) required")
        if len([t for t in tc if tc[t] > 0]) < 5:
            err("eval errors: all five error types should be used")
    if strict and split == "dev" and len(errs) != 6:
        err(f"dev errors: {len(errs)} (6 required)")


def check_global(data):
    for name, rows in data.items():
        for r in rows or []:
            for s in all_strings(r):
                ns = S.normalize(s)
                for d in DENY:
                    if d in ns:
                        err(f"{name}: denied name fragment {d!r} in {s[:80]!r}")
                for d in SENSITIVE:
                    if re.search(r"(?<!\w)" + re.escape(d), ns):
                        warn(f"{name}: possibly sensitive personal term {d!r} in {s[:80]!r}")


def validate_dir(d: Path, split: str, strict: bool):
    print(f"== {d} ({split}, {'strict' if strict else 'partial'})")
    data = {f: load_jsonl(d / f) for f in FILES}
    for f, rows in data.items():
        if rows is None:
            (err if strict else warn)(f"{d.name}/{f}: file missing")
    cases = data["cases.jsonl"] or []
    check_global(data)
    if cases:
        check_cases(cases, split, strict)
    if data["queries.jsonl"] is not None:
        check_queries(data["queries.jsonl"], cases, split, strict)
    if data["assistant_tasks.jsonl"] is not None:
        check_tasks(data["assistant_tasks.jsonl"], cases, split, strict)
    if data["media_scripts.jsonl"] is not None:
        check_media(data["media_scripts.jsonl"], cases, split, strict)
    if data["injected_errors.jsonl"] is not None:
        check_errors(data["injected_errors.jsonl"], cases, split, strict)
    return data


def cross_split(dev, ev):
    dc = {c["case_id"]: c for c in dev["cases.jsonl"] or []}
    ec = {c["case_id"]: c for c in ev["cases.jsonl"] or []}
    if set(dc) & set(ec):
        err(f"dev and eval share case ids {set(dc) & set(ec)}")
    for a, ca in dc.items():
        ta = set(S.tokens(ca["narrative"]))
        for b, cb in ec.items():
            tb = set(S.tokens(cb["narrative"]))
            j = len(ta & tb) / max(1, len(ta | tb))
            if j > 0.35:
                warn(f"dev {a} and eval {b} narratives are similar (token Jaccard {j:.2f})")
    dq = {S.normalize(q["text"]) for q in dev["queries.jsonl"] or []}
    for q in ev["queries.jsonl"] or []:
        if S.normalize(q["text"]) in dq:
            err(f"eval query {q['query_id']} duplicates a dev query")


def main(argv):
    if len(argv) >= 2 and argv[0] == "--partial":
        validate_dir(Path(argv[1]), "partial", False)
    else:
        which = argv[0] if argv else "all"
        res = {}
        for split in (("dev", "eval") if which == "all" else (which,)):
            res[split] = validate_dir(HERE / split, split, True)
        if which == "all":
            cross_split(res["dev"], res["eval"])
    for w in warnings:
        print("WARNING:", w)
    for e in errors:
        print("ERROR:", e)
    print(f"-- {len(errors)} error(s), {len(warnings)} warning(s)")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
