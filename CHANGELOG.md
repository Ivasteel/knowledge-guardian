# Changelog

## [1.0.0-research] - 2026-12-14

First repository version of the Knowledge Guardian research prototype used in the dissertation
"Business transformation management based on artificial intelligence" (specialty 073 "Management",
NTU "Kharkiv Polytechnic Institute").

### Contents
- Application (`app/`), configuration with frozen parameters (`config/`), runtime scripts
  (`runtime_env.sh`, `setup_env.sh`, `run_demo.sh`, `run_experiments.sh`, `check_runtime.py`) and pinned
  dependencies (`requirements.txt`, `requirements.lock.txt`).
- Synthetic development and frozen evaluation data sets with generation scripts and validator (`datasets/`).
- Experiments A-F, scoring, tuning, report and screenshot scripts (`experiments/`), tests (`tests/`).
- Frozen evaluation run `results/run_20261211T160308Z/` (11.12.2026, not re-run) and the development run
  `results/dev_runs/devtest_final/` used to seed the demonstration database.
- Management models of Chapter 3 of the dissertation with tests and reference outputs (`management_models/`).
- Research protocol, evidence register and limitations (`research/`), screenshots (`screenshots/`).

### Changes relative to the original research workspace
- Excluded: intermediate development runs, generated demonstration state, local logs, raw cloud call logs with
  account metadata, media binaries of experiment C (`REPOSITORY_MANIFEST/EXCLUDED_FILES.tsv`).
- Local absolute paths in recorded results and scripts replaced by repository-relative paths or placeholders
  (`REPOSITORY_MANIFEST/REDACTED_FILES.tsv`); SQLite state databases updated in the same way.
- The deny list of `datasets/validate_datasets.py` is read from the `KG_DENY_TERMS` variable instead of naming
  organisations in the code; names of real organisations removed from two notes and the generation rules.
- `runtime_env.sh`: the base interpreter defaults to `python3.12` from `PATH`.
- New documentation: `README.md`, `README.uk.md`, `CITATION.cff`, `management_models/README.md`,
  `management_models/check_reproduction.py`.
- Code logic, synthetic data and frozen results are unchanged.
- Documentation for publication: README in English and Ukrainian with architecture diagrams, interface
  screenshots and an evaluation summary; `docs/ARCHITECTURE.md`, `docs/EVALUATION.md`, `docs/REPRODUCIBILITY.md`;
  logo in `docs/assets/`; author ORCID in `CITATION.cff`. No licence has been granted.
