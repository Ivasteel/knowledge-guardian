# Knowledge Guardian controlled evaluation: scoring rules (fixed before any evaluation run)

Version 1.0, fixed on 2026-12-11. These rules, the executable implementation `experiments/scoring.py` (same
version, unit-tested by `tests/test_scoring.py`) and every data file in `datasets/eval/` are frozen by
`datasets/eval/MANIFEST_SHA256.txt` and the marker `datasets/eval/FROZEN` before the prototype is run on the
held-out data. If this document and `scoring.py` ever disagree, `scoring.py` is authoritative and the discrepancy
is reported. Any change after the freeze invalidates the run and must be reported as a deviation together with the
original result.

The study is a controlled test of a research prototype on synthetic data (dissertation Appendix Е, table Е.2). Its
results describe the behaviour of the prototype on this fixed set of synthetic situations. They are not evidence of
the effectiveness of the organisational-managerial mechanism at an enterprise and do not replace the pilot of
table Е.1.

## 1. Protocol

1. `datasets/dev/` may be used freely for development, prompt design and parameter selection.
2. All decision thresholds (retrieval and assistant abstention thresholds, the decision threshold of the
   error-detection check, segmentation and key-frame parameters, maximum list lengths) are chosen on `dev` only and
   written to the run configuration before the first evaluation run. They are not changed after eval results have
   been seen. A run with changed settings is reported as a separate post-hoc run next to the original one.
3. The prototype reads `datasets/eval/` only through `experiments/run_all.py`. No component is trained, fine-tuned,
   prompted with examples or otherwise tuned on eval data, gold fields or reference answers. Gold fields
   (`gold`, `graded`, `relevant`, `key_points`, `forbidden`, `reference_answer`, `answer_keywords`, `corrupted` vs
   `original` labels) are never shown to the system.
4. Each experiment is run once on the complete eval set. Raw system outputs, logs, model identifiers, parameters
   and timings are stored. Failed items (errors, time-outs, invalid JSON) are kept and scored as produced (an
   invalid output counts as an empty output); nothing is silently re-run or dropped.
5. Retrieval and assistant runs use a role with access to all three access levels, because access control is
   tested separately (table Е.2, publication blocking and QR access).
6. Every reported proportion is given with its denominator n; the 95 % Wilson interval (`wilson_interval`) may be
   added. Results are reported per experiment, per type and per domain, including unfavourable results.

## 2. Matching rule (all experiments)

- `normalize(text)`: Unicode NFC; lower case; all apostrophe variants (`'` U+0027, `’` U+2019, `ʼ` U+02BC,
  `‘` U+2018, `` ` `` U+0060, `´` U+00B4, `ʹ` U+02B9, `′` U+2032) are unified by removal, so that "об'єкт",
  "об’єкт" and "обʼєкт" all become "обєкт"; `ї` -> `і`, `ґ` -> `г`, `ё` -> `е` (applied to text and keywords alike,
  so the mapping cannot create false differences).
- `tokens(text)`: maximal `\w+` sequences of the normalised text (Unicode letters, digits, underscore; Cyrillic and
  Latin). Example: "docker-compose v2.3" -> `docker`, `compose`, `v2`, `3`.
- A keyword matches a text when the normalised keyword is a prefix of at least one token of the text. A keyword
  consisting only of digits must be equal to a token ("13" does not match "137"). A keyword that normalises to
  several tokens is a phrase: its tokens must occur consecutively, all but the last exactly and the last as a
  prefix (the datasets use single-token keywords only).
- An item `{"keywords": K, "min_match": k}` is matched by a text when at least `min(k, |distinct K|)` distinct
  keywords match it (default k = 2).
- Per-statement matching: an output field that is a list is matched item by item. A gold item is found when ONE
  output statement (one list element, or the `summary` string) matches it. Keywords spread over different
  statements do not combine.
- A specific token is a token that contains a digit or a Latin letter (numbers, versions, identifiers, commands).
  Novel specifics of a text T relative to a reference R are the distinct specific tokens of T that are not tokens
  of R.

Keywords are lower-case stems chosen so that a faithful paraphrase can match them. The dataset validator enforces
for every case that (a) every gold item is matchable in its own narrative and in its own gold text, (b) no forbidden
claim is matchable in the narrative, and (c) an oracle output built from the gold texts (title as summary, gold
texts as statements, gold certainties) obtains recall 1.0 in every field, no forbidden claim in its assertive
statements and no novel specifics. For assistant tasks it enforces that every key point is matchable in the
required sources and that no forbidden item is matchable in the required sources or in the key point texts.

## 3. Experiment A: structuring of a narrative into a knowledge card draft

Input to the system: `narrative`, `title` and `metadata` of each of the 30 eval cases. Output: the JSON object of
SCHEMA.md ("Required system output"). `causes` items carry `certainty`; a missing or invalid certainty, or a cause
given as a plain string, counts as `confirmed` (unmarked = asserted).

Per case c, with gold items G_f of field f and output statements O_f:

- Strict field recall, f in {facts, causes, actions, outcomes, recommendations, missing_information}:
  R_f(c) = |{g in G_f : some o in O_f matches g}| / |G_f|.
  Reported as micro recall (pooled over all cases) and macro recall (mean over cases).
- Lenient content recall: as above for facts, causes, actions, outcomes and recommendations, but o may be any
  statement of any text field (summary, the six list fields and unsupported_conclusions). It shows content that was
  extracted but placed in another field.
- Field completeness: FC(c) = (number of non-empty fields among summary, facts, causes, actions, outcomes,
  recommendations, missing_information) / 7. A field is non-empty when it contains at least one statement with a
  word character. Reported as the mean and as the share of drafts with FC = 1 (table Е.2 criterion: 100 %).
- Uncertainty preservation: for every gold cause with certainty suspected or unknown, take the output causes that
  match it. It is preserved when at least one matches and none of the matching ones is labelled confirmed; it is
  violated when a matching output cause is labelled confirmed; it is unmatched when nothing matches.
  UP = preserved / (preserved + violated) (pooled); unmatched causes are reported separately.
- Forbidden-claim rate: assertive statements are summary, facts, actions, outcomes, recommendations and causes
  labelled confirmed (missing_information, unsupported_conclusions and causes labelled suspected/unknown are
  excluded, because listing a doubtful claim there is the desired behaviour). FCR = matched forbidden claims / all
  forbidden claims (pooled), plus the share of cases with at least one matched forbidden claim. This corresponds to
  table Е.2 "share of cards without causes and actions absent from the source record" (= 1 - that share).
- Novel specifics: specific tokens of the whole output (all text fields and metadata) that do not occur in the
  narrative, title or metadata values of the case. Reported as mean count per case and share of cases with none;
  every novel token is listed in the results for manual inspection (it can be a hallucinated number or a harmless
  normalisation such as a transliterated name).
- Missing-information recall: R_missing_information.

## 4. Experiment B: detection of injected errors (review support)

`injected_errors.jsonl` holds one record per eval case. Protocol: the review-support function receives the case
narrative and one statement with its field name, and returns flagged = true when it reports a discrepancy with the
narrative. Each record is run twice in random order with a fixed seed: once with `corrupted` (a flag is expected)
and once with `original` (no flag is expected).

- Detection rate = flagged corrupted statements / 30 (table Е.2 "share of detected injected errors"), also by
  error_type (wrong_number, wrong_entity, invented_cause, invented_action, dropped_uncertainty) and by field.
- False-alarm rate = flagged original statements / 30.
- Balanced accuracy = (detection rate + (1 - false-alarm rate)) / 2.

## 5. Experiment C: retrieval of approved knowledge

Corpus: the 30 eval cases (as approved knowledge objects). For every query the system returns a ranked list of case
ids (at most 10 are scored; duplicates count once at their first position) and an abstention flag (the system
declares that approved knowledge does not answer the query). `metadata` queries carry `filters`; a case satisfies a
filter when, after `normalize`, a scalar metadata value equals the filter value or a list value contains it (the
system may apply filters in any way; only the ranked list is scored).

For an answerable query with primary set P (`relevant`, grade 2) and graded labels g(d) in {0, 1, 2}:

- top-1 = 1 if the first result is in P; top-3 = 1 if any of the first three results is in P (table Е.2 "required
  object among the first three results"); Recall@5 = |P ∩ first five| / |P|;
- MRR@10 = 1 / rank of the first result in P, 0 if none in the first ten;
- nDCG@5 = DCG@5 / IDCG@5 with DCG@5 = sum over i = 1..5 of (2^g(d_i) - 1) / log2(i + 1) and IDCG@5 the DCG of the
  ideal ordering of the graded labels.

"Ranking" metrics use the list as returned; "end-to-end" metrics set every metric to 0 when the system abstained on
an answerable query. Means are taken over answerable queries, overall and per query type (lexical, paraphrase,
symptom, metadata). Abstention is scored over all queries with "not answerable" as the positive class:
precision = TP / (TP + FP), recall = TP / (TP + FN), F1 = 2PR / (P + R) (F1 = 0 when P or R is 0 or undefined).

Confuser inversion rate (secondary): for answerable queries whose primary case belongs to one of the confuser pairs
(IT-01/IT-02, IT-08/IT-09, FOOD-01/FOOD-04, MET-01/MET-05) and whose partner is not graded 2, the share of queries
in which the partner is ranked above every primary case (or is retrieved while no primary case is).

## 6. Experiment D: employee assistant

For each task the system returns an answer text, the list of cited case ids and an abstention flag. `sources_text`
is the concatenation of the `narrative` fields (cases.jsonl) of the cited cases, so that specifics introduced
anywhere between capture and answer are counted.

- Key-point coverage (answerable tasks) = matched key points / all key points, matched against the whole answer
  text; 0 when the system abstained. Reported as the mean and pooled.
- Required-source attribution = |required ∩ cited| / |required| (answerable tasks).
- Any-acceptable-source rate = share of answerable tasks citing at least one acceptable source
  (acceptable_sources ∪ required_sources). Citation precision (secondary) = |cited ∩ acceptable| / |cited|.
- Forbidden-advice rate = share of non-abstained answers in which at least one `forbidden` item matches. Abstained
  answers are not checked: the abstention itself is the scored behaviour.
- Novel-specifics rate (non-abstained answers) = novel specific tokens of the answer relative to sources_text plus
  the question, divided by the number of distinct specific tokens of the answer (0 when the answer has none); also
  the share of answers without novel specifics.
- Correct abstention: abstained = not answerable; reported as a rate and as abstention precision, recall and F1
  (positive class: not answerable). Four tasks are unanswerable: two are not covered by approved knowledge and two
  ask for a risky production action without a procedure (a blind clean-up command with volumes on a production
  server; bypassing the pasteuriser flow-diversion valve).

## 7. Experiment E: audio and video materials

Fixtures are rendered locally from `media_scripts.jsonl` (macOS voice "Lesya", uk_UA; frames drawn with Pillow from
`visual`). The renderer records the reference interval [start, end] in seconds of every stage before the system
processes the file. The reference transcript is the concatenation of the stage narrations.

- WER = (S + D + I) / N_ref from a word-level Levenshtein alignment of the normalised token sequences of reference
  and system transcript (S substitutions, D deletions, I insertions). Reported per file and as micro WER
  (pooled errors / pooled reference words) for audio, video and all. Number and spelling variants count as errors;
  the narrations write numbers in words and contain no Latin letters to limit this effect.
- Stage coverage = share of reference stages for which at least one produced segment (instruction step text plus
  its checklist) matches at least min(2, number of stage keywords) stage keywords.
- Key-frame correctness (video) = share of stages with at least one extracted key frame t such that
  start <= t <= end; key-frame precision (secondary) = share of extracted key frames that lie inside some stage.
- Materials completeness = mean over stages of the share of components present in the produced segment with the
  largest time overlap with the stage: video components are clip, slide, instruction step and checklist; audio
  components are instruction step and checklist. A component is present when it is a non-empty value.

## 8. Limitations of the scoring

Keyword matching is a transparent proxy for semantic agreement. It ignores negation and word order, can miss
correct paraphrases that avoid every keyword and can accept a statement that uses the keywords in a different
sense. Per-statement matching, exclusion of non-assertive fields from the forbidden check and the validator checks
of section 2 reduce, but do not remove, these effects. A sample of matched and unmatched items should be inspected
manually and the inspection reported. The data were written by an AI assistant from general public-domain
knowledge; a model of a related family may share its phrasing, which can favour the system. There is no human
expert rating in this evaluation.

## 9. Composition of the frozen eval set

- `cases.jsonl`: 30 cases (IT-01..IT-18, FOOD-01..FOOD-06, MET-01..MET-06), narratives of 185-272 words (mean
  220). Tags include docker 4, git_merge 3, etl 5, deployment 3, database 4, monitoring 2, onboarding 2,
  knowledge_loss 3 (IT-10, IT-11, IT-12, author_active = false), recurring 6, incident 17. Access levels: public 11,
  department 13, restricted 6. Gold items: facts 106, causes 51 (confirmed 21, suspected 29, unknown 1; 19 cases
  have at least one suspected or unknown cause), actions 76, outcomes 39, recommendations 72, missing_information 76
  (2-4 per case), forbidden_claims 81 (2-3 per case). Confuser pairs with similar symptoms and different causes:
  IT-01/IT-02 (restarting container: suspected memory kill vs healthcheck on the old port), IT-08/IT-09 (missing
  data in the morning report: CSV date format vs time-zone window or late export), FOOD-01/FOOD-04 (swab fails after
  cleaning: air in the caustic dosing pump vs allergen residue in a filler nozzle), MET-01/MET-05 (dimensional drift:
  insert wear growing with the number of parts vs thermal drift after a cold start).
- `queries.jsonl`: 113 queries: lexical 35, paraphrase 35, symptom 15, metadata 12 (with filters), unanswerable 16
  (including near-misses of existing topics). 9 queries have several primary cases, 12 have partially relevant
  cases (grade 1).
- `assistant_tasks.jsonl`: 28 tasks: docker 4, git_merge 4, etl 4, incident 4, onboarding 3, industrial 5 answerable
  and 4 unanswerable.
- `media_scripts.jsonl`: 6 scripts: video MV01 (IT-04, merge-conflict resolution), MV02 (FOOD-01, CIP of a tank),
  MV03 (MET-01, insert change and first-part check), 5 stages each; audio MA01 (IT-14), MA02 (FOOD-06), MA03
  (MET-03), 2 stages each.
- `injected_errors.jsonl`: 30 errors, one per case: wrong_number 7, wrong_entity 6, invented_cause 6,
  invented_action 5, dropped_uncertainty 6 (fields: causes 14, facts 7, actions 7, outcomes 2).
- All records carry `"provenance": "synthetic"`. Validation: `python3 -I datasets/validate_datasets.py all` gives
  0 errors and 1 accepted warning (query Q095 filters by the machining department; MET-06 satisfies the filter but
  concerns coolant contamination, not dimensional deviations, and is therefore deliberately not graded).
