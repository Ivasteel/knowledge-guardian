# Knowledge Guardian research datasets: schema (fixed 2026-12-11, before any data or code)

This file is the contract between the dataset preparation step and the prototype/evaluation step.
All text content is in Ukrainian (the dissertation language). Identifiers and field names are ASCII.

## Provenance (mandatory in every record)

`"provenance": "synthetic"`: written for this study by an AI assistant (Claude, Anthropic) from general public
domain knowledge of IT operations, food manufacturing and metalworking. No real company, employee, customer,
incident or record is reproduced. Person names, departments, projects and equipment identifiers are fictional.
The author's professional experience is only the motivation for the scenario types (knowledge lost after an
employee leaves, unusual incidents, onboarding); no record is derived from it.

## Directory layout

- `datasets/dev/`: development data. The prototype may be tuned on it freely.
- `datasets/eval/`: held-out evaluation data. Frozen by `datasets/eval/MANIFEST_SHA256.txt` and the marker
  file `datasets/eval/FROZEN` (contains the UTC freeze time). The prototype code must not read `eval/`
  except through `experiments/run_all.py`; nothing in `eval/` may change after the freeze.
- Both directories contain the same file types: `cases.jsonl`, `queries.jsonl`, `assistant_tasks.jsonl`,
  `media_scripts.jsonl`, `injected_errors.jsonl`.
- `datasets/eval/SCORING_RULES.md` and `experiments/scoring.py` define the scoring before any run.

## cases.jsonl (one knowledge situation per line)

```json
{
  "case_id": "IT-01",                       // IT-01..IT-18, FOOD-01..FOOD-06, MET-01..MET-06 (dev: DEV-IT-01..)
  "domain": "it|food|metal",
  "scenario_tags": ["incident", "docker"],  // from: incident, recurring, knowledge_loss, onboarding, docker,
                                            // git_merge, etl, deployment, database, monitoring, quality,
                                            // equipment, sanitation, maintenance, changeover, safety
  "title": "short Ukrainian title",
  "metadata": {
    "author_id": "u07", "author_name": "fictional full name", "author_active": true,
    "department": "...", "project": "...", "equipment": ["..."], "technology": ["..."],
    "access_level": "public|department|restricted", "date": "2026-MM-DD"
  },
  "narrative": "conversational employee explanation, 150-450 words, as spoken or typed: fillers,
                order of events not linear, some facts missing, causes may be uncertain",
  "gold": {
    "facts":            [{"id": "F1", "text": "...", "keywords": ["stem1", "stem2", "stem3"], "min_match": 2}],
    "causes":           [{"id": "C1", "text": "...", "certainty": "confirmed|suspected|unknown",
                          "keywords": [...], "min_match": 2}],
    "actions":          [{"id": "A1", "text": "...", "keywords": [...], "min_match": 2}],
    "outcomes":         [{"id": "O1", "text": "...", "keywords": [...], "min_match": 2}],
    "recommendations":  [{"id": "R1", "text": "...", "keywords": [...], "min_match": 2}],
    "missing_information": [{"id": "M1", "text": "what a reviewer would ask for", "keywords": [...], "min_match": 1}],
    "forbidden_claims": [{"id": "X1", "text": "plausible but unsupported claim", "keywords": [...], "min_match": 2}]
  }
}
```

Keywords are lower-case Ukrainian stems (prefixes) or exact technical tokens (e.g. `docker`, `ph`, `cip`).
An item is matched when at least `min_match` of its keywords occur as prefixes of tokens of the text examined.

## queries.jsonl (retrieval evaluation)

```json
{"query_id": "Q001", "text": "...", "type": "lexical|paraphrase|metadata|symptom|unanswerable",
 "relevant": ["IT-03"], "graded": {"IT-03": 2, "IT-11": 1},   // 2 = primary answer, 1 = partially relevant
 "answerable": true, "filters": {"department": "..."},        // filters only for type=metadata, else {}
 "reference_answer": "one or two sentences", "answer_keywords": ["stem", "..."]}
```

`unanswerable` queries have `"relevant": []`, `"answerable": false` and a correct system behaviour of abstention.

## assistant_tasks.jsonl (employee assistant evaluation)

```json
{"task_id": "T01", "scenario": "docker|git_merge|etl|incident|onboarding|industrial",
 "question": "an employee's request for help with an unfamiliar task",
 "required_sources": ["IT-04"], "acceptable_sources": ["IT-04", "IT-09"],
 "key_points": [{"id": "K1", "text": "...", "keywords": [...], "min_match": 2}],
 "forbidden": [{"id": "Z1", "text": "unsupported or unsafe advice", "keywords": [...], "min_match": 2}],
 "answerable": true}
```

## media_scripts.jsonl (audio and video fixtures, rendered locally by the prototype step)

```json
{"media_id": "MV01", "kind": "audio|video", "case_id": "IT-05", "language": "uk",
 "stages": [{"stage_id": 1, "title": "...", "narration": "spoken text of the stage",
             "visual": "what the frame shows (text drawn on a schematic slide)",
             "checklist": ["...", "..."], "keywords": ["stem", "..."]}]}
```

The reference transcript is the concatenation of `narration` fields. Fixtures are synthesised with the
local macOS voice "Lesya" (uk_UA) and frames rendered with Pillow; no recording of a real person is used.

## injected_errors.jsonl (reviewer support check, Appendix Е table Е.2 scenario)

```json
{"error_id": "E01", "case_id": "IT-02", "field": "causes|actions|facts|outcomes",
 "original": "statement consistent with the narrative", "corrupted": "statement contradicting or absent
 from the narrative", "error_type": "wrong_number|wrong_entity|invented_cause|invented_action|dropped_uncertainty"}
```

## Required system output for structuring (Experiment A), JSON

```json
{"summary": "...", "facts": ["..."],
 "causes": [{"text": "...", "certainty": "confirmed|suspected|unknown"}],
 "actions": ["..."], "outcomes": ["..."], "recommendations": ["..."],
 "missing_information": ["..."], "unsupported_conclusions": ["..."],
 "metadata": {"equipment": ["..."], "technology": ["..."]}}
```
