<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img src="docs/assets/logo.svg" alt="Knowledge Guardian logo" width="88">
  </picture>
</p>

<h1 align="center">Knowledge Guardian</h1>

<p align="center">
  A research prototype for AI-supported management of operational knowledge<br>
  in small and medium-sized enterprises
</p>

<p align="center">
  Vasyl Ivchyk · Department of Management,<br>
  National Technical University "Kharkiv Polytechnic Institute"<br>
  <a href="https://orcid.org/0009-0005-2997-8488">ORCID 0009-0005-2997-8488</a> · <a href="https://scholar.google.com/citations?user=eb42rKcAAAAJ">Google Scholar</a>
</p>

<p align="center">
  <img alt="Python 3.12" src="https://img.shields.io/badge/Python-3.12-3B4A5E">
  <img alt="Platform: macOS on Apple Silicon" src="https://img.shields.io/badge/platform-macOS%20on%20Apple%20Silicon-3B4A5E">
  <img alt="Status: research prototype" src="https://img.shields.io/badge/status-research%20prototype-6B7280">
  <img alt="Data: synthetic" src="https://img.shields.io/badge/data-synthetic-6B7280">
  <img alt="Licence: not granted" src="https://img.shields.io/badge/licence-not%20granted-6B7280">
</p>

<p align="center"><b>English</b> · <a href="README.uk.md">Українська</a></p>

**Contents:** [About](#about) · [Version 1.1.0](#version-110-prototype-development-after-the-research-release) · [Managerial directions](#managerial-directions) ·
[Interface](#interface) · [Architecture](#architecture) · [Evaluation](#evaluation) ·
[Quick start](#quick-start) · [Reproducibility](#reproducibility) ·
[Repository structure](#repository-structure) · [Limitations](#limitations) · [Citation](#citation) ·
[Use of generative AI](#use-of-generative-ai) · [Licence](#licence)

## About

Knowledge Guardian was built for the PhD dissertation *Business transformation management based on
artificial intelligence* (specialty 073 Management, National Technical University "Kharkiv Polytechnic
Institute", in preparation).

The dissertation proposes an organisational and managerial mechanism for the operational knowledge of
industrial small and medium-sized enterprises. Managers decide which knowledge is critical and ask employees
to record it. Designated specialists check every record before others may use it. Managers turn the
accumulated cases into improvement measures. Knowledge Guardian is the software instrument used to implement
and test this mechanism. The scientific contribution is the mechanism, meaning its roles, rules, review and
managerial decisions, rather than the software.

The application runs locally with open models and sends no data to external services; the only exception
is an optional cloud-model comparison in the experiments. All data in this repository are synthetic, the experiments involved no human participants, and the prototype has not been
deployed at any enterprise.

## Version 1.1.0: prototype development after the research release

> **Status.** Released as [`v1.1.0`](https://github.com/Ivasteel/knowledge-guardian/releases/tag/v1.1.0) on 2026-12-19. The published research
> release [`v1.0.0-research`](https://github.com/Ivasteel/knowledge-guardian/releases/tag/v1.0.0-research) remains the
> scientific baseline: the evaluation results below were obtained with it, and the functions added in 1.1.0 were
> **not** used in experiments A-F. The frozen data sets, experiment code, parameters and results are unchanged.

**Research objectives supported by the prototype.** The dissertation develops an organisational and managerial
mechanism of operational knowledge management for industrial small and medium-sized enterprises. The prototype
serves three purposes: to show how critical operational knowledge is captured and preserved, to implement the
roles and rules of the mechanism, and to apply the dissertation's method for evaluating the effectiveness and
economic feasibility of the transformation.

**Scientific contribution.** The contribution is the managerial mechanism and its evaluation method, not the
software: (1) preservation of critical operational knowledge, prioritised by a knowledge criticality index;
(2) an organisational mechanism with expert review, approval by the process owner and managerial decisions;
(3) an integral index of transformation effectiveness with financial and economic net present value and ordered
decision rules (Chapter 3 of the dissertation).

**Knowledge capture and two-stage approval.**

```mermaid
flowchart LR
  C(["Employee records experience<br/>text, voice or video"]) --> D["AI draft<br/>marked, hidden from others"]
  D --> R{"Expert review<br/>checklist D.6"}
  R -- "rework" --> D
  R -- "approve" --> O{"Process owner<br/>approval"}
  O -- "return" --> D
  O -- "approve" --> K[("Knowledge base<br/>current version, history, QR code")]
```

A draft never becomes visible without both decisions. Only the active process owner can publish; an archived
record cannot return to use through earlier approvals and is not counted as verified knowledge. In this mode the
assistant shows an answer only when every reference points to an approved record that the user may see and that
was given to the model; otherwise it abstains and records the reason. This checks the sources, not the factual
correctness of the answer.

**Management analytics and economic evaluation.** Process priority (need and feasibility), knowledge criticality
with Fréchet bounds, a preservation portfolio within a working-time budget, the integral effectiveness index with
bounds for incomplete data, financial and economic NPV with switching values and sensitivity, and the ordered
decision rules. The calculation module is a byte-identical copy of the verified Chapter 3 module, and regression
tests compare it with the published reference values. All enterprise values are illustrative (conditional
metalworking enterprise B), not measured data; inputs changed in the interface apply only to the current session.

<p align="center"><img src="screenshots/v11_design/macbook_1512x982/02_analytics_overview.png" alt="Management analytics overview" width="760"></p>
<p align="center"><sub><b>Management analytics.</b> Critical knowledge, loss risk, holders, transformation results and the decision rule (illustrative data).</sub></p>

<p align="center"><img src="screenshots/v11_design/macbook_1512x982/10_capture_result.png" alt="Knowledge capture with workflow progress" width="760"></p>
<p align="center"><sub><b>Knowledge capture.</b> Synthetic voice recording, transcript and AI draft; the progress bar shows the next step (labelled recorded model output).</sub></p>

<p align="center"><img src="screenshots/v11_design/macbook_1512x982/13_owner_approval.png" alt="Process owner approval after expert review" width="760"></p>
<p align="center"><sub><b>Two-stage approval.</b> The process owner decides after the expert review.</sub></p>

<p align="center"><img src="screenshots/v11_design/macbook_1512x982/15_knowledge_card.png" alt="Approved knowledge card with history and QR code" width="760"></p>
<p align="center"><sub><b>Knowledge base.</b> Approved card with source, version history and QR code.</sub></p>

<p align="center"><img src="screenshots/v11_design/macbook_1512x982/07_analytics_decision.png" alt="Economic evaluation and managerial decision" width="760">
<img src="screenshots/v11_design/iphone_390x844/01_home_manager.png" alt="Manager home screen on a smartphone" width="200"></p>
<p align="center"><sub><b>Decision and mobile view.</b> Ordered decision rules with unrounded inputs; the manager's start screen on a smartphone.</sub></p>

**Launch (1.1.0).** After `./setup_env.sh`:

```bash
./run_demo.sh --defence                     # demonstration of enterprise B on a separate disposable database
KG_LIVE_MODELS=0 ./run_demo.sh --defence    # without models: prepared recording uses labelled recorded model output
./run_demo.sh --defence --reset             # reset only the disposable demonstration database
```

On macOS, `Knowledge_Guardian_Demo.command` starts the same demonstration by double-click (recorded mode,
no reset) and opens the browser; `Knowledge_Guardian_Stop.command` stops it. The guided page
"Демонстрація для захисту" walks through the three contributions in about three minutes; the script is in
[DEMO_DEFENCE.md](DEMO_DEFENCE.md) (Ukrainian). The application listens on localhost only.

**Verification of 1.1.0.** 226 unit and integration tests, including regression tests against the reference values
of the dissertation, plus browser checks with Playwright: `tools/e2e_defence_demo.py` (the full workflow with
negative access checks, live or recorded), `tools/e2e_analytics.py` and `tools/ui_smoke.py`.

**Roles are simulated.** The role selector in the profile chooses a research identity; it is not authentication,
and the prototype is not a production access-control system.

## Managerial directions

1. **Operational knowledge capture and training materials.** An employee describes an operation or an
   unusual situation in text, by voice or on video, for example recorded with a smartphone. Local models
   transcribe the recording and prepare a draft knowledge card or training materials: key frames, short
   clips, slides, an instruction and a checklist.
2. **Structuring, professional validation and preservation of experience.** Each AI draft is marked as such
   and hidden from other employees until a designated reviewer checks it against a checklist. Publication
   without review is blocked. Approved knowledge is versioned, restricted by role and department, linked to
   its current version by a QR code, and remains available after its author leaves.
3. **Analysis of accumulated knowledge and managerial recommendations.** Proposals for process improvement
   are derived from approved cards and refer to them. Only a manager can accept a proposal and turn it into an
   improvement measure with an owner and a deadline.

An **employee assistant** supports the second and third directions. It answers questions only from approved
records and cites them. When the records do not support an answer, it abstains and the question is logged as
a knowledge gap for the manager. Commands suggested by the model are shown as text with a warning and are never
executed.

## Interface

Screenshots of the running application with synthetic data. The interface is in Ukrainian.

<p align="center">
  <img src="screenshots/dissertation_v17/E1_training_materials_from_video.png" alt="Training materials prepared from a video: slide preview, video clips and checklist" width="760">
</p>
<p align="center"><sub><b>Capture.</b> Training materials prepared from a video of an operation: slide, clips and checklist.</sub></p>

<p align="center">
  <img src="screenshots/dissertation_v17/E2_case_card_draft_review_approved.png" alt="Knowledge card: AI draft, flags for the reviewer, approved card with versions and QR code" width="760">
</p>
<p align="center"><sub><b>Validation.</b> (a) Draft card prepared by the local model; (b) flags for the reviewer;
(c) approved card with version history and QR code.</sub></p>

<p align="center">
  <img src="screenshots/dissertation_v17/E3_recommendations_manager_decision.png" alt="Improvement proposals with references and the manager's decision" width="760">
</p>
<p align="center"><sub><b>Managerial decision.</b> (a) Accepted and rejected improvement proposals with references
to cards; (b) the resulting improvement measure.</sub></p>

<p align="center">
  <img src="screenshots/m5_assistant_mobile.png" alt="Employee assistant on a smartphone answering with a reference to an approved record" width="280">
</p>
<p align="center"><sub><b>Assistant.</b> Answer on a smartphone with a reference to an approved record.</sub></p>

All screenshots and their sources are listed in [screenshots/INDEX.md](screenshots/INDEX.md).

## Architecture

```mermaid
flowchart TD
  A(["Manager assigns capture of experience"]) --> E(["Employee records experience"])
  E -- "text" --> STR
  E -- "voice" --> ASR
  E -- "video" --> MED

  subgraph LOCAL["Local AI processing, offline"]
    ASR["Speech recognition<br/>whisper medium"]
    STR["Knowledge card draft<br/>Qwen2.5-7B-Instruct via MLX,<br/>rule-based consistency checks"]
    MED["Training materials from video<br/>speech recognition, stages, key frames,<br/>clips, slides, checklist"]
  end

  ASR --> STR
  STR --> DRAFT["AI draft<br/>marked, hidden from other employees"]
  MED --> DRAFT
  DRAFT --> REV{"Reviewer checks<br/>against a checklist"}
  REV -- "rework" --> DRAFT
  REV -- "approve" --> KB[("Approved knowledge, SQLite<br/>versions, access levels, QR codes,<br/>audit log, full-text index")]

  Q(["Employee asks a question"]) --> SEARCH
  KB --> SEARCH["Hybrid search<br/>BM25 and multilingual-e5, RRF"]
  SEARCH --> AST["Assistant answers with references<br/>or abstains"]
  AST -- "no supported answer" --> GAP["Knowledge gap<br/>on the manager dashboard"]

  KB --> PROP["Improvement proposals<br/>local model, from approved cards"]
  PROP --> DEC{"Manager accepts<br/>or rejects"}
  DEC -- "accept" --> MEAS["Improvement measure<br/>owner and deadline"]
```

- **Interface:** Streamlit (`app/streamlit_app.py`), with roles simulated through a profile selector.
- **Core:** `app/kg/workflow.py` enforces the rules of the mechanism for every role; SQLite stores records
  with immutable versions, an append-only audit log and an FTS5 index.
- **Local models**, used offline after a single download: Qwen2.5-7B-Instruct (4-bit, MLX) for structuring,
  consistency checks, stage detection, assistant answers and improvement proposals; multilingual-e5-base for
  semantic search; whisper medium for speech recognition.
- **Improvement proposals** are generated by the experiment pipeline and loaded into the demonstration
  database; the interface implements the manager's decision.

The experiments call the same application modules and compare them with baselines without generative AI:

```mermaid
flowchart LR
  DS[("Frozen synthetic data set<br/>SHA-256 manifest")] --> RUN["run_all.py<br/>experiments A-F"]
  RUN --> MOD["Application modules<br/>structuring, search, media,<br/>workflow rules, assistant"]
  RUN --> BASE["Baselines without<br/>generative AI"]
  MOD --> SC["Fixed scoring rules"]
  BASE --> SC
  SC --> RES[("Run folder<br/>metrics, raw outputs, logs")]
```

Module-level description: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Evaluation

Controlled experiments were run once, on 11 December 2026, on a frozen synthetic data set. It contains
30 narratives from IT, food production and metalworking, 113 search queries, 28 assistant tasks and
6 synthetic audio and video recordings. The experiments test whether the implemented functions and rules
behave as designed. They do not measure productivity, time savings or financial effects at any enterprise.

| Experiment | Measure | Result |
|---|---|---|
| A. Structuring of 30 narratives | Drafts with all seven card fields | 28 / 30 |
| | Source content kept in the card (key items) | 78.5 % |
| | Uncertain causes presented as confirmed | 0 / 30 (24 kept, 6 omitted) |
| A. Review support, 30 inserted errors | Errors flagged by model and rules combined | 27 / 30 |
| | False alarms on correct statements | 2 / 30 |
| B. Search, 113 queries (97 answerable) | Required record in top 3, hybrid search | 93 / 97 |
| | The same, counting abstentions as misses | 44 / 97 |
| | Correct abstentions on unanswerable queries | 16 / 16 |
| C. Speech in 6 synthetic recordings | Word error rate, clean / with noise | 6.5 % / 21.7 % |
| D. Rules of the management process | Checks passed | 203 / 204 |
| E. Assistant, 28 tasks (24 answerable) | Correct decisions to answer or abstain | 24 / 28 |
| | Answers with prohibited advice | 2 / 20 |
| F. Same inputs, structured storage without generative AI vs prototype | Key points covered in answers | 63.2 % vs 55.6 % |
| | Missing information flagged in cards | 0 % vs 48.7 % |

The single failed check in D is one draft without the mandatory "actions" field. The abstention thresholds
of the search proved too strict: it often abstained although the required record ranked in the top three,
which is why the figure with abstentions is much lower. A supplementary run of a cloud model (Claude Sonnet 5.5) on the
same tasks kept 97.4 % of source content and covered 85.8 % of key points; its advantage may be overstated
because the synthetic texts were written by a model from the same developer. Full results with denominators:
[docs/EVALUATION.md](docs/EVALUATION.md).

## Quick start

Requirements: a Mac with Apple Silicon (tested on Apple M1 Pro, macOS 27.2.1), Python 3.12 (tested with
3.12.6 from python.org) and `ffmpeg`. Linux and Windows are not supported and have not been tested.

```bash
git clone https://github.com/Ivasteel/knowledge-guardian.git
cd knowledge-guardian
./setup_env.sh                  # virtual environment, pinned packages, local models, Chromium
./run_demo.sh                   # demonstration at http://localhost:8501
KG_LIVE_MODELS=0 ./run_demo.sh  # browse the demonstration without loading the models
./run_demo.sh --defence         # version 1.1.0: defence demonstration on a disposable database
```

`setup_env.sh` downloads about 6.5 GB of model files once and keeps the runtime outside the repository, by
default in `~/Library/Application Support/KnowledgeGuardian` (variable `KG_RUNTIME`). The demonstration uses its
own database built from the development set, not the evaluation data. Further details, in Ukrainian:
[RUNTIME_ENVIRONMENT.md](RUNTIME_ENVIRONMENT.md), [DEMO_SCENARIO.md](DEMO_SCENARIO.md) and
[MOBILE_ACCESS.md](MOBILE_ACCESS.md).

## Reproducibility

```bash
python3 -I datasets/validate_datasets.py             # schema and content rules of the synthetic data
shasum -a 256 -c datasets/eval/MANIFEST_SHA256.txt   # the frozen evaluation set is unchanged
python3 -I management_models/check_reproduction.py   # management models: outputs match the references
source ./runtime_env.sh && "$KG_VENV/bin/python" -I -m pytest -q -p no:cacheprovider tests
./run_experiments.sh                                  # rerun A-F into a new results/run_<UTC>/ folder
```

The first three commands need only Python 3. A rerun leaves the frozen run untouched but rewrites
`results/LATEST.md`. Tested environment, verification record and notes on this public copy:
[docs/REPRODUCIBILITY.md](docs/REPRODUCIBILITY.md).

## Repository structure

```text
app/                   Streamlit interface and core modules (app/kg/)
config/                model settings and frozen experiment parameters
datasets/              synthetic development and evaluation sets, generation scripts, validator
experiments/           experiments A-F, fixed scoring, reports, screenshot scripts
management_models/     management models of Chapter 3 of the dissertation, with reference outputs
research/              experiment protocol, evidence register, limitations (Ukrainian)
results/               frozen evaluation run, development run used by the demonstration, summary
screenshots/           interface screenshots with synthetic data
tests/                 unit and integration tests
docs/                  architecture, evaluation, reproducibility, logo
REPOSITORY_MANIFEST/   files excluded from or edited for this public copy
```

## Limitations

- The data are synthetic and the samples are small: differences of a few percentage points are not stable.
- No people took part in the experiments. The reviewer's and manager's decisions were simulated, and review
  time was not measured.
- Content scores are based on matching key word stems. They show that source information was preserved,
  not that it is correct, and finding no prohibited statements does not prove that none exist.
- Machine time is not working time. The results say nothing about productivity, time savings, decision
  quality or economic effects at any enterprise, and they are not pilot or implementation results.
- Version 1.1.0 uses illustrative enterprise values; its management analytics show the method, not results of any
  enterprise. Live model output varies between runs.
- The prototype has no authentication, user administration or security hardening and runs only on macOS with
  Apple Silicon.

Details: [research/LIMITATIONS.md](research/LIMITATIONS.md) (Ukrainian).

## Citation

Please cite the software using [CITATION.cff](CITATION.cff) or the entry below.

```bibtex
@software{ivchyk_knowledge_guardian_2026,
  author  = {Ivchyk, Vasyl},
  title   = {Knowledge Guardian: research prototype for AI-supported management of operational knowledge},
  year    = {2026},
  version = {1.0.0-research},
  url     = {https://github.com/Ivasteel/knowledge-guardian},
  note    = {Research prototype, PhD research in Management, National Technical University "Kharkiv Polytechnic Institute"}
}
```

The entry above cites the research release used for the experiments A-F; cite it for the scientific results.
Version 1.1.0 (prototype development) has its own metadata in [CITATION.cff](CITATION.cff), which also lists the research release.

Author: Vasyl Ivchyk, ORCID [0009-0005-2997-8488](https://orcid.org/0009-0005-2997-8488), [Google Scholar profile](https://scholar.google.com/citations?user=eb42rKcAAAAJ).

## Use of generative AI

The prototype code, the calculation scripts, the synthetic texts and parts of this documentation were prepared
with the assistance of generative AI tools, Claude (Anthropic) and ChatGPT (OpenAI), under the direction of the
author, who is responsible for the content. The synthetic texts of the data sets were written by the Claude
language model specifically for this study.

## Licence

No licence has been granted. The repository is publicly visible, but public visibility does not make it open
source: copyright law reserves all rights to the author by default. Under GitHub's Terms of Service, other
GitHub users may view and fork the repository on GitHub. Any other reuse, modification or redistribution of the
code, data, documentation or images requires the author's permission until a `LICENSE` file is added.

The local models are not included and are downloaded by `setup_env.sh` under their own licences:
Qwen2.5-7B-Instruct (Apache-2.0), multilingual-e5-base (MIT), whisper (MIT).
