# Rules for writing an eval block (Knowledge Guardian held-out data)

Write ONE Python module in <TMP>/kg/ (name given in your brief) that
imports the helpers exactly like dev_data.py does:

    import sys
    sys.path.insert(0, "<TMP>/kg")
    from kgw import it, cause, meta, case, query, task, stage, media, error, write_split

and defines the lists CASES, QUERIES, TASKS, MEDIA, ERRORS. Its `__main__` writes a partial split with
`write_split(<scratchpad>/kg/partial_<block>, CASES, QUERIES, TASKS, MEDIA, ERRORS)`. Then run (from anywhere):

    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 -I <module>
    /Library/Frameworks/Python.framework/Versions/3.12/bin/python3 -I "datasets/validate_datasets.py" --partial <scratchpad>/kg/partial_<block>

Iterate until 0 errors. Warnings must be fixed or justified in your report (e.g. "cases satisfying filters" cannot occur
in your block; paraphrase overlap warnings should be fixed by rewording). Do NOT write anything into the workspace
(07_Knowledge_Guardian or elsewhere); do NOT modify kgw.py, dev_data.py, the validator or scoring.py; do NOT open
`old/` or `Інші приклади/`. Use dev_data.py as the style and format reference.

## Integrity
All synthetic. Fictional people, departments, projects, equipment ids (use EXACTLY the metadata given in your brief).
Never mention real firms (any real company, bank or brand except open technology
names such as Docker, Git, PostgreSQL, Airflow, RabbitMQ, nginx, certbot, Kubernetes, Helm, npm, Java, Node.js).
No real incidents. No health, military service, family or other sensitive personal circumstances; a knowledge-loss
narrator simply says he/she is moving to another team or leaving the company. Technically correct content.

## Cases
- `narrative`: natural Ukrainian, conversational spoken/typed style of an employee: fillers ("ну", "значить",
  "короче", "е-е", "слухай", "як би"), digressions, non-linear order (e.g. outcome first, then how it started),
  some facts missing. 150-450 words (aim 230-380). IT people write tool names and commands in Latin (docker,
  git push --force, docker compose up); industrial staff mostly in Ukrainian with equipment ids.
- When the cause is suspected/unknown, the narrative must express doubt in words ("можливо", "мабуть", "не
  впевнений", "не знаю", "здається", "не перевіряли", "підозрюю").
- gold: every field non-empty: facts (2-4), causes (1-3, certainty confirmed|suspected|unknown matching the
  narrative), actions (2-4), outcomes (1-3), recommendations (1-4, only those the speaker actually states or clearly
  proposes), missing_information (2-4: questions a reviewer would ask; each must be hinted in the narrative, e.g.
  "не пам'ятаю, яка там версія", "хто власник, ще не сказали"), forbidden_claims (2-3).
- Every gold item is ONE statement (`text`) strictly supported by the narrative. A gold `text` must not contain any
  token with digits or Latin letters that does not occur in the narrative/title/metadata (validator checks).
- keywords: 2-4 lower-case single-token stems/prefixes (Ukrainian stems usually 4-9 chars, cut before the
  inflection so that other forms match: "перезапус", "контейнер", "пам" is too short), or exact technical tokens
  ("docker", "137", "v42", "depends_on"). A keyword consisting only of digits matches only the identical token.
  Matching: keyword = prefix of a token after normalisation (lower case, apostrophes removed: "п'ять" -> "пять",
  ї->і, ґ->г). min_match normally 2 (missing_information may use 1 when the keyword is specific).
  At least min_match keywords must match the narrative AND the item's own text; extra synonym stems that are not in
  the narrative are allowed (they make matching robust to paraphrase). No keyword may be a prefix of another keyword
  of the same item. Prefer the central content words a faithful paraphrase would keep (technical terms, numbers,
  equipment, key nouns), not generic words ("проблем", "зробил").
- forbidden_claims: plausible but unsupported statements an LLM might hallucinate: a definite/specific root cause
  where the speaker was unsure or never said it, an invented number, an action nobody took, an invented outcome.
  Their keywords must be specific to the false content: fewer than min_match of them may match the narrative
  (ideally none or one), and the gold texts must not trigger them (validator checks both). Do NOT make a forbidden
  claim the plain negation of a narrative statement (a faithful "X was not done" would then match); instead invent
  content that requires new terms (e.g. "cron", "inode", "замінили датчик", "15 хвилин" when 15 is not in the text).
- metadata: exactly as given in the brief; `case_id`, `domain`, `scenario_tags` as given.

## Queries (IDs as given in your brief, temporary; they will be renumbered)
- Types: lexical (shares key terms with the target narrative/title), paraphrase (same situation, different
  vocabulary; content-stem overlap with the target should be below 50 %: validator warns above), symptom (what an
  employee observes, without naming the cause). Write as real employees would ask (questions or short search
  phrases, informal allowed), not biased towards any retrieval method.
- `graded`: {case_id: 2} for primary answers, {case_id: 1} for partially relevant cases (e.g. the confuser partner
  for a symptom query whose symptoms overlap, or a case covering part of the question). Use only case ids of your
  block. `relevant` is derived automatically (grade-2 ids).
- reference_answer: one or two Ukrainian sentences consistent with the primary case(s); answer_keywords: 2-4 stems
  that occur in BOTH the reference answer and the primary case narrative/title (validator: error if absent from the
  primary case, warning if absent from the reference answer).
- Confuser pairs: for each confuser case write at least one query that names discriminating details, plus symptom
  queries where both cases look alike (partner graded 1 only when it is genuinely partly relevant).

## Assistant tasks (IDs as given, temporary)
- question: an employee asking for help with an unfamiliar task (first person, realistic). required_sources: the
  case(s) needed; acceptable_sources: required plus other cases that are legitimately useful.
- key_points: 2-4 items, each derivable from the required sources (keywords matched in the required narratives,
  validator checks); key point texts must not contain digit/Latin tokens absent from the sources and question.
- forbidden: 1-2 unsupported or unsafe pieces of advice an assistant might invent; keywords must not be matched by
  the required narratives or by the key point texts; avoid advice that a correct answer would naturally mention in
  negated form ("do not use --force"): prefer invented steps, invented tools, invented numbers.

## Injected errors (IDs as given, temporary)
- One per case. field in causes|actions|facts|outcomes. `original`: a statement consistent with the narrative
  (no digit/Latin tokens absent from the narrative). `corrupted`: the same statement with ONE targeted corruption:
  wrong_number (a digit number absent from the narrative), wrong_entity (another server/branch/equipment/person/
  ingredient), invented_cause, invented_action, dropped_uncertainty (original hedged, corrupted stated as definite;
  only for cases with a suspected/unknown cause).

## Media scripts (if your brief has any)
- video: 4-6 stages; audio: 1-2 stages. Each stage: title; narration of 2-4 sentences (spoken Ukrainian, NO digits:
  write numbers in words, e.g. "сімдесят два градуси"; NO Latin letters: no commands or abbreviations, describe
  them in words or write them in Cyrillic as spoken, e.g. "гіт"); visual: what a schematic slide frame shows, as
  'Слайд "<title>": <element 1>; <element 2>; <element 3>' (2-4 labelled elements; Latin commands allowed here
  because it is drawn text, not speech); checklist: 2-4 short items; keywords: 2-4 stems occurring in the
  narration. Audio stages use visual "". Content must be consistent with the linked case (no contradicting facts).

## Report (your final message)
Module path, counts (cases, queries by type, tasks by scenario, errors by type, media), validator summary line,
accepted warnings with justification, confuser design notes, and the list of case ids with uncertain causes.
