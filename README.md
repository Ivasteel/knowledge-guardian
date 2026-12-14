# Knowledge Guardian: research prototype

Ukrainian version: [README.uk.md](README.uk.md)

Knowledge Guardian is a functioning research prototype developed in connection with a PhD dissertation in
Management (specialty 073 "Management", National Technical University "Kharkiv Polytechnic Institute",
dissertation "Business transformation management based on artificial intelligence", in preparation).
In the dissertation it is the implementation instrument of an organisational and managerial mechanism of
operational knowledge management for small and medium-sized industrial enterprises. The software alone is not
the scientific result: the mechanism (roles, rules, review, manager decisions) is.

The prototype is not a product. It is not deployed at any company and is not qualified for production use:
there is no authentication, no user administration, no security hardening and no commercial infrastructure.
All data in this repository are synthetic. No people took part in the experiments; reviewer and manager
decisions in the experiments are simulated.

## Managerial purpose

The prototype supports three management directions of the mechanism:

1. **Capture and training materials.** An employee describes an operation or an unusual situation in text,
   by voice or on video (for example, recorded with a smartphone). Local AI models turn it into a draft
   knowledge card or into training materials (key frames, slides, video clips, a checklist).
2. **Validation before use.** Every AI draft is marked as such and is hidden from other employees until a
   designated reviewer checks it against a checklist and approves it. Publication without review is blocked.
   Approved knowledge is versioned, searchable with role-based access, linked by a QR code to its current
   version and remains available after its author leaves.
3. **Management decision support.** The assistant answers only from approved records, with references, and
   abstains when knowledge is insufficient (the question is recorded as a knowledge gap). Recommendations for
   process improvement are derived from accumulated cases; only a manager can accept a recommendation and turn
   it into an improvement measure with an owner and a deadline.

## What is implemented

| Module (`app/kg/`) | Function |
|---|---|
| `db.py` | SQLite: users, assignments, submissions, media, records with immutable versions (triggers), review decisions, QR tokens, recommendations, measures, knowledge gaps, append-only audit log, FTS5 index |
| `roles.py` | Manager, employee, reviewer, knowledge coordinator and system roles; access levels public, department, restricted |
| `workflow.py` | Manager assignment, submission, marked AI draft, review checklist, rework, approval, blocked publication without review, authorised search, versions, archive, QR, deactivation of an author with knowledge preserved, recommendations decided only by a manager, manager dashboard |
| `structuring.py`, `llm.py` | Structuring of a narrative by a local language model into the card schema (facts, causes with certainty, actions, outcomes, advice, missing information, unconfirmed conclusions) and consistency checks against the source text (model and rules) |
| `retrieval.py`, `embeddings.py` | FTS5 BM25, semantic search (multilingual-e5-base), hybrid search (RRF), metadata filters, abstention threshold |
| `assistant.py`, `safety.py` | Assistant restricted to approved records with references and abstention; generated commands are shown as text with a warning and never executed |
| `media.py` | Speech recognition (whisper), stage detection, key frames, clips, PPTX/PNG slides, Markdown/DOCX instruction, checklist; synthetic media generation for the experiments |
| `recommendations.py` | Improvement proposals from accumulated cards with references to their basis |
| `conventional.py` | Baselines without generative AI (experiment F) |
| `qr.py` | QR code per record, independent decoding with OpenCV |

User interface: `app/streamlit_app.py` (Ukrainian, light monochrome theme, adapted to smartphones). Screenshots
and their sources: [screenshots/INDEX.md](screenshots/INDEX.md).

## Supported environment (as tested)

- Apple Silicon Mac. Tested on Apple M1 Pro, 32 GB RAM, macOS 27.2.1. The generation model runs on
  [MLX](https://github.com/ml-explore/mlx), which requires Apple Silicon; Linux and Windows are **not supported
  and not tested**.
- Python 3.12 (tested with the python.org build 3.12.6). Package versions are pinned in
  `requirements.lock.txt` (full dependency closure of `requirements.txt`).
- `ffmpeg` (tested 8.1.1, e.g. Homebrew) for the media pipeline; the macOS `say` command with the Ukrainian
  voice "Lesya" to synthesise the media of experiment C.
- Disk space for models: about 5 GB for the two Hugging Face models (Qwen2.5-7B-Instruct 4-bit and
  multilingual-e5-base) and 1.4 GB for whisper medium, plus the Playwright Chromium browser used only for
  screenshots.

### Local AI models

Downloaded once by `setup_env.sh` at pinned revisions (safetensors only, no `trust_remote_code`); afterwards
everything runs offline (`HF_HUB_OFFLINE=1`).

| Role | Model | Revision | Licence |
|---|---|---|---|
| Generation | `mlx-community/Qwen2.5-7B-Instruct-4bit` | `c26a38f6a37d0a51b4e9a1eb3026530fa35d9fed` | Apache-2.0 |
| Embeddings | `intfloat/multilingual-e5-base` | `d128750597153bb5987e10b1c3493a34e5a4502a` | MIT |
| Speech recognition | openai-whisper `medium` | checkpoint SHA-256 verified by openai-whisper | MIT |

### Optional external AI integration

The supplementary "cloud model comparison" (`experiments/run_all.py --cloud-comparison results/<run_id>`) calls
Claude Sonnet 5.5 through the Claude Code command line tool with the user's own account, from an empty working
directory, on synthetic data only. It is not needed for the application, the tests or the main experiments.
No API keys or credentials are stored in this repository. The raw call log of that condition contains account
and session metadata and is therefore not published (see `REPOSITORY_MANIFEST/EXCLUDED_FILES.tsv`); the model
outputs and metrics are published in `results/run_20261211T160308Z/cloud_model_comparison/`.

## Installation and use

The runtime (virtual environment, model cache, browsers) lives outside the repository, by default in
`~/Library/Application Support/KnowledgeGuardian` (variable `KG_RUNTIME`; every location can be overridden,
see `runtime_env.sh` and [RUNTIME_ENVIRONMENT.md](RUNTIME_ENVIRONMENT.md), in Ukrainian).

```bash
./setup_env.sh                      # venv from requirements.lock.txt, models, Chromium, whisper; idempotent
source ./runtime_env.sh
"$KG_VENV/bin/python" -I check_runtime.py                              # offline check of packages and models
"$KG_VENV/bin/python" -I -m pytest -q -p no:cacheprovider tests        # software tests
./run_demo.sh                       # demonstration UI at http://localhost:8501 (separate demo database)
KG_LIVE_MODELS=0 ./run_demo.sh      # browse the demonstration without loading the models
./run_experiments.sh                # tests + experiments A-F on the frozen evaluation set into a new results/run_<UTC>/
```

The setup script uses `python3.12` from `PATH` (override with `KG_PYTHON`). The demonstration database is
seeded from the development set and the recorded development run `results/dev_runs/devtest_final/`; it is not
evaluation data. Step-by-step demonstration: [DEMO_SCENARIO.md](DEMO_SCENARIO.md); smartphone access in the same
Wi-Fi network: [MOBILE_ACCESS.md](MOBILE_ACCESS.md) (both in Ukrainian).

Checks that need only Python 3 (no third-party packages):

```bash
python3 -I datasets/validate_datasets.py             # schema and content rules of the synthetic data
shasum -a 256 -c datasets/eval/MANIFEST_SHA256.txt   # the frozen evaluation set is unchanged
python3 -I management_models/test_kg_models.py       # management models of the dissertation
python3 -I management_models/check_reproduction.py   # recompute and compare with the reference outputs
```

## Research materials

- `datasets/`: synthetic development and evaluation sets (`SCHEMA.md`, frozen evaluation set with
  `MANIFEST_SHA256.txt` and fixed scoring rules `SCORING_RULES.md`). The texts were written by the Claude
  language model specifically for this study; names, departments and equipment are invented; there are no
  real companies, employees or records. Generation scripts and rules: `datasets/generation_scripts/`.
- `experiments/`: experiments A (structuring and review support), B (retrieval), C (audio and video),
  D (management-process checks), E (assistant), F (conventional versus AI-supported knowledge management),
  fixed scoring (`scoring.py`), development tuning, report and screenshot scripts.
- `research/`: experiment protocol, evidence register and limitations (in Ukrainian).
- `results/run_20261211T160308Z/`: the frozen evaluation run reported in the dissertation (11.12.2026,
  2284 s on Apple M1 Pro; summary in [results/LATEST.md](results/LATEST.md), in Ukrainian). It was not re-run
  for this repository. Examples: the combined automatic checks detected 27 of 30 errors deliberately inserted
  into drafts; 203 of 204 management-process checks passed, the failure being one draft without the mandatory
  "actions" field.
- `management_models/`: standard-library implementations of the management models of Chapter 3 of the
  dissertation (readiness assessment, process prioritisation, knowledge criticality and loss risk,
  transformation effectiveness, economic evaluation) with tests and reference outputs. All parameter values are
  illustrative or scenario assumptions, not enterprise data. See
  [management_models/README.md](management_models/README.md).
- `screenshots/`: interface screenshots taken automatically from the running application with synthetic data.

## Limitations

The results are measurements of a local prototype on a small synthetic data set in a controlled environment.
They say nothing about employee productivity, time savings, decision quality or economic effects at any
enterprise, and they are not pilot or implementation results. Scores based on key word stems measure the
preservation of source information, not semantic or expert correctness; the absence of detected prohibited
statements does not mean that no invented content exists; machine time is not working time; differences of a few
percentage points are not stable at this sample size. Details: [research/LIMITATIONS.md](research/LIMITATIONS.md).

## Differences from the original research workspace

This repository is a sanitised copy of the research implementation. Code logic, synthetic data and the frozen
results are unchanged. Excluded files (with size, SHA-256 of the original and reason) are listed in
`REPOSITORY_MANIFEST/EXCLUDED_FILES.tsv`: intermediate development runs, generated demonstration state, local logs
with machine paths or network addresses, raw cloud call logs, and the media binaries of experiment C (they are
regenerated by the experiment). Local absolute paths in recorded results were replaced by repository-relative
paths or placeholders such as `<TMP>`; every changed file is listed with both SHA-256 values in
`REPOSITORY_MANIFEST/REDACTED_FILES.tsv`. See [CHANGELOG.md](CHANGELOG.md).

## Use of generative AI

The prototype code, the calculation scripts, the synthetic texts and parts of this documentation were prepared
with the assistance of generative AI tools (Claude by Anthropic and ChatGPT by OpenAI) under the direction of the
author, who is responsible for the content.

## Licence

No licence has been selected yet. Until a `LICENSE` file is added, no permission to reuse, modify or
redistribute the code or data is granted. Third-party models are subject to their own licences (table above).

## Citation

See [CITATION.cff](CITATION.cff).
