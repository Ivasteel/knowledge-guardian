# Changelog

## [1.1.0] - 2026-12-19

Prototype development after the research release. The functions added in 1.1.0 were not used in experiments
A-F; `v1.0.0-research` remains the scientific baseline. Includes the maintenance changes listed under 1.0.1-research below.

### Fixed (2026-12-19, final review)
- Sensitivity chart of the financial NPV: bars are no longer stacked (`stack=None`); the two parameter bounds are
  drawn side by side (`yOffset`), so bounds with the same sign are shown separately. A browser check verifies that
  every bar starts at zero, bars do not overlap and the scale is the same (enterprise A and a modified scenario B).
- The two economics charts (cumulative discounted flow, sensitivity of the financial NPV) were empty: their
  Vega-Lite field name "тис. грн" contains a period, which Vega-Lite reads as a nested field. Fields now use safe
  identifiers with Ukrainian axis titles; a browser check verifies the drawn marks and plotted values. Calculations
  unchanged.
- `CITATION.cff` describes version 1.1.0 and keeps the research release 1.0.0-research under `references`.

### Interface (2026-12-19, no change to calculations or workflow rules)
- One visual system (`app/kg_style.py`, `.streamlit/config.toml`): light theme, dark blue, white and neutral greys,
  one icon style, cards, status pills, workflow progress indicator (capture -> AI draft -> expert review -> owner
  approval -> knowledge base), knowledge cards marked "AI draft / under review / approved".
- Navigation by simulated role; the role selector and the research-prototype mode are shown in the header; service
  sections of the manager cabinet (life cycle, continuity, audit log, backup) moved to a secondary row.
- Management analytics overview: transformation results row, knowledge loss risk chart, holder concentration chart,
  portfolio chart, labelled process priority matrix; synthetic and illustrative data labelled.
- "Демонстрація для захисту" page: a 2-3 minute guided path through the three scientific contributions.
- `tools/design_shots.py`: screenshots at MacBook, presentation and iPhone sizes.

Not published. New functionality for the defence demonstration in Management; it was not used in experiments A-F of
`v1.0.0-research`, whose data sets, frozen run, prompts and parameters are unchanged. The research behaviour (approval
by the expert reviewer publishes a record) stays the default; the new behaviour is enabled by `KG_APPROVAL_MODE=owner`.

### Added
- `app/kg/methodology/`: byte-identical copy of the verified Chapter 3 model module (`kg_models.py`, hash checked by a
  test) and scenario functions moved without formula changes from the calculation scripts: process priority, knowledge
  significance, Fréchet bounds, loss risk, knowledge criticality index, preservation portfolio, integral effectiveness
  index with bounds, financial and economic NPV, switching values, sensitivity, mechanism variants, AI break-even
  condition and the ordered decision rules. 19 regression tests against the number registers of Articles 2 and 3.
- `app/kg/management.py`: two-step approval (expert review with checklist D.6, then the process owner), business
  processes, critical knowledge and holders (a deactivated holder no longer counts), the nine-stage knowledge life cycle
  with review dates, preservation portfolio within a working-time budget. New tables only; version 1.0 tables unchanged.
- `app/kg/maintenance.py`: SQLite backups with integrity checks, restore only into disposable demo databases, upload
  validation (extension, size, content signature).
- User interface: "Управлінська аналітика" (overview, critical knowledge calculator, processes, preservation measures,
  effectiveness, economics, decision rules; inputs change only within the session), owner approval, life cycle,
  backup, employee deactivation, clearer messages when local models fail, names instead of identifiers.
- Defence demonstration on a separate disposable database: `./run_demo.sh --defence`, `DEMO_DEFENCE.md`,
  `demo/seed_defence.py`, synthetic voice and recorded local-model output in `demo/defence_assets/`.
- Browser checks: `tools/ui_smoke.py`, end-to-end scenario `tools/e2e_defence_demo.py` (passes with live local models).

### Changed
- `KnowledgeGuardian.review` calls the hook `_after_expert_approval` (version 1.0 behaviour unchanged).
- Search labels without technical terms; approved status shown in results.

### Fixed (independent audit, 2026-12-18)
- Decision rules received financial and economic NPV rounded to 0.1 thousand UAH, so a small negative value could
  become zero and change the decision. Values now keep full precision; rounding is applied only for display.
  `decide_checked` treats missing or non-finite values as undefined (rule 2) and an unknown launch-condition state as
  not met (rule 1); when the index bounds fall into different levels the lower level applies (text after table 3.25).
- Analytics tabs no longer pass computed results through widget state. Only inputs are kept (per enterprise and
  scenario, `app/kg/analytics_state.py`) and every tab recomputes; inputs survive tab switches; changed and manually
  overridden inputs are labelled; reset buttons restore the dissertation assumptions; the sensitivity chart and the
  switching values state their reference scenario and use the session assumptions.
- Overview failed when every knowledge object was a deficit; `best_portfolio` with no eligible measures fell back to
  the reference example; a holder departure probability below the common-event value (0.05) raised an exception.
- The "AI drafts" tab listed draft titles to users without draft access.
- Destructive operations: disposable directories are checked by resolved path, symlinks, allowed locations,
  protected application folders and a signed marker; browser tools bind to 127.0.0.1.

### Fixed (second independent audit, 2026-12-18)
- P0: `ManagedKnowledgeGuardian.publish` let any user republish an archived record through historical approvals. Only
  the active process owner may publish a non-archived record whose latest, not yet current version passed expert
  review and owner approval; repeated publication is blocked (no new publish event, review date unchanged); unknown
  users and records give controlled, audited denials. `start_revision`, `send_to_review`, `edit_draft`, `review` and
  `owner_approve` cannot return an archived record to use.
- P0: archived records counted as verified knowledge. "Operational" now means an approved version and not archived
  (previous approved version stays valid during a revision); used by the knowledge inventory, summary, dashboard,
  recommendations (`_is_approved`), search, assistant, QR access and life cycle.
- P1: incomplete or lower-than-current targets no longer yield a preservation effect; such measures are listed with
  reasons and excluded from the portfolio; an incomplete mandatory safety measure blocks the portfolio; inputs are
  validated before storage.
- P1: managed-mode assistant answers are checked by `app/kg/grounding.py` (references only to approved, accessible
  records given to the model; every list item cited; model failures and empty answers abstain with a recorded
  reason). The Experiment E procedure is unchanged. Source checks do not establish factual correctness.
- P1: full demonstration backup (SQLite + application-owned files + manifest with SHA-256) and verified restore into
  disposable locations only (paths, symlinks, hashes, integrity; previous state kept; coordinator confirmation in the
  UI). Database-only copies are labelled as such. `demo/seed_demo.py` never deletes the research demo state.
- P1: launch and safety conditions default to "unknown" (rule 1) outside the labelled defence assumption.
- Release hygiene: caches excluded; workstation names removed from exported test results.

### Added (tests)
- 56 further tests after the second audit (226 in total); earlier: 75 new tests (170 in total): decision rules at and around every boundary, missing and non-finite inputs,
  display-precision independence, scenario-state propagation, knowledge inventory edge cases, negative access
  scenarios (employee, reviewer bypass, unrelated department, direct draft access, search and assistant), disposable
  path safety, a full backup and restore round trip.
- `tools/e2e_analytics.py` (39 browser checks against register values and an independent closed-form NPV);
  `tools/e2e_defence_demo.py` now asserts every step, including negative steps and assistant refusal; the assistant
  without live models is labelled "no live model" and shows only approved sources found by keyword search.

## 1.0.1-research maintenance changes, prepared 2026-12-17 (never released separately; included in 1.1.0)

Maintenance only. The research release `v1.0.0-research` remains the scientific baseline and is not changed or
re-tagged. Synthetic data sets, the frozen evaluation run, prompts, model identifiers and frozen parameters are
unchanged (`config/FROZEN_CONFIG_SHA256.txt` and `datasets/eval/MANIFEST_SHA256.txt` verify).

### Fixed
- Stored file paths no longer depend on where the prototype folder is located. `app/kg/config.py` adds
  `portable_path` (application-owned files are stored relative to the prototype root), `portable_derived` (the same
  for media materials, slide decks and documents) and `resolve_path` (relative values are resolved from the root
  independently of the working directory; existing absolute records stay readable and are mapped into the current
  folder after a move; values that would leave the root through `..` or symbolic links are rejected; a stale path is
  never resolved to a file of another copy of the application; explicitly external media directories keep their
  absolute paths; missing files are reported as non-existent paths).
- Writers use portable paths: `KnowledgeGuardian.register_media`, the video page of `app/streamlit_app.py`,
  `demo/seed_demo.py` and experiment D (`experiments/exp_d_workflow.py`). Readers use `resolve_path`: key frames and
  slide previews of the video page, and the media hash check of experiment D (no longer dependent on the working
  directory).

### Added
- `tests/unit/test_media_paths.py`: 13 regression tests for portable path handling.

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
