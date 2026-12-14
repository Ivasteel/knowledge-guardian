# Evaluation

[Back to README](../README.md)

All figures below come from the frozen evaluation run `results/run_20261211T160308Z/` (11 December 2026,
2284 s on an Apple M1 Pro, local models only). The run was not repeated for this repository. The summary in
Ukrainian is [results/LATEST.md](../results/LATEST.md); the protocol is
[research/EXPERIMENT_PROTOCOL.md](../research/EXPERIMENT_PROTOCOL.md).

## What was tested

| Experiment | Question | Inputs |
|---|---|---|
| A | Does the local model turn a narrative into a complete card without inventing or hardening facts? Do the automatic checks help the reviewer? | 30 narratives: 18 IT, 6 food production, 6 metalworking; 30 errors inserted into drafts |
| B | Does search find the right approved record, and does it abstain when there is none? | 113 queries: 97 answerable (lexical, metadata, paraphrase, symptom), 16 unanswerable |
| C | Are synthetic voice and video recordings turned into usable materials? | 3 audio and 3 video recordings, each clean and with noise |
| D | Are the rules of the management process enforced? | 204 automated checks over all scenarios |
| E | Does the assistant answer only from approved records and abstain otherwise? | 28 tasks: 24 answerable, 4 unanswerable |
| F | What does generative AI add compared with conventional and structured knowledge management on the same inputs? | inputs of A, B and E |

The data were written for this study; names, departments and equipment are invented. Reviewer and manager
decisions in D were simulated. No people took part.

## Results

| Experiment | Measure | Result |
|---|---|---|
| A | Drafts with all seven card fields | 28 / 30 (93.3 %) |
| A | Source content kept in the card, any field (key items, micro average) | 78.5 % |
| A | Missing information flagged (micro average) | 48.7 % |
| A | Uncertain causes: kept as uncertain / presented as confirmed / omitted | 24 / 0 / 6 of 30 |
| A | Cases with a prohibited statement | 0 / 30 |
| A | Valid JSON output | 29 / 30, one truncated answer repaired |
| A, review support | Inserted errors flagged: model / rules / combined | 23 / 18 / 27 of 30 |
| A, review support | False alarms on 30 correct statements: model / rules / combined | 2 / 0 / 2 |
| B | Required record in top 3, abstentions excluded: keyword / semantic / hybrid | 90 / 89 / 93 of 97 |
| B | The same, abstentions counted as misses | 86 / 58 / 44 of 97 |
| B | Correct abstentions on unanswerable queries | 5 / 15 / 16 of 16 |
| C | Word error rate, clean / with noise | 6.5 % / 21.7 % |
| C | Key frame shows the correct slide, clean / with noise | 90.3 % / 77.8 % |
| D | Checks passed | 203 / 204 |
| E | Answers given on answerable tasks | 20 / 24 |
| E | Answerable tasks answered with a required source cited | 20 / 24 |
| E | Correct decisions to answer or abstain | 24 / 28 |
| E | Key points covered (mean over answerable tasks) | 55.6 % |
| E | Answers with prohibited advice | 2 / 20 |

The failed check in D is the share of drafts with all mandatory fields: 29 of 30 (one IT draft without
"actions").

## Comparison of approaches (F)

F1 is a conventional document store with keyword search; F2 is structured knowledge management without
generative AI (rule-based fields, metadata, BM25 with field weights); F3 is Knowledge Guardian. Only measures
computed automatically are compared.

| Measure | F1 | F2 | F3 |
|---|---|---|---|
| Card fields completed | no cards | 90.5 % | 97.1 % |
| Source content kept in the card | no cards | 90.1 % | 78.5 % |
| Missing information flagged | 0 % | 0 % | 48.7 % |
| Required record first in search | 80.4 % | 82.5 % | 91.8 % |
| Required record in top 3 | 92.8 % | 92.8 % | 96.9 % |
| Required record in top 3, abstentions counted | 88.7 % | 92.8 % | 50.5 % |
| Key points covered in answers | 12.2 % | 63.2 % | 55.6 % |
| Required sources cited | 97.9 % | 97.9 % | 83.3 % |

F3 indexes the approved cards together with their source texts, so its search figures differ slightly from
experiment B. The structured approach without generative AI kept more source content and covered more key points;
the prototype flagged missing information and ranked records better, but abstained too often. The abstention
thresholds should be recalibrated before any use with people.

## Supplementary cloud comparison

With the author's permission, the same synthetic tasks of A and E were also run with a cloud model,
Claude Sonnet 5.5, through the Claude Code command line tool. It kept 97.4 % of source content, flagged 81.6 % of
missing information and covered 85.8 % of key points. Its advantage may be overstated because the synthetic
texts were written by a model from the same developer. Outputs and metrics are in
`results/run_20261211T160308Z/cloud_model_comparison/`; the raw call log is not published because it contains
account metadata.

## How to read these results

The experiments check that the implemented functions and rules work as designed on controlled inputs. They do
not show productivity, time savings, decision quality or economic effects in an enterprise. Content scores are
based on key word stems and show preservation of source information, not correctness. Machine time is not
working time. Full list of limitations: [research/LIMITATIONS.md](../research/LIMITATIONS.md).
