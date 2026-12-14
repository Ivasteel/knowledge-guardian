# Reproducibility

[Back to README](../README.md)

## Tested environment

| Item | Version |
|---|---|
| Hardware | Apple M1 Pro, 32 GB RAM |
| Operating system | macOS 27.2.1 (arm64) |
| Python | 3.12.6, python.org build |
| Python packages | 92 distributions pinned in `requirements.lock.txt` (top-level pins in `requirements.txt`) |
| ffmpeg | 8.1.1 |
| Speech synthesis for experiment C | macOS `say`, Ukrainian voice "Lesya" |

Other operating systems have not been tested. The generation model runs on MLX, which requires Apple Silicon.

## Runtime layout

`runtime_env.sh` defines every location outside the repository; `app/kg/config.py` is its Python counterpart.

| Variable | Default | Content |
|---|---|---|
| `KG_RUNTIME` | `~/Library/Application Support/KnowledgeGuardian` | root of the runtime |
| `KG_VENV` | `$KG_RUNTIME/venv` | virtual environment |
| `HF_HOME` | `$KG_RUNTIME/hf_home` | Hugging Face model cache |
| `PLAYWRIGHT_BROWSERS_PATH` | `$KG_RUNTIME/ms-playwright` | Chromium for screenshots |
| `KG_WHISPER_DIR` | `~/.cache/whisper` | whisper checkpoint |
| `KG_PYTHON` | `python3.12` from `PATH` | interpreter used to create the environment |

Details in Ukrainian: [RUNTIME_ENVIRONMENT.md](../RUNTIME_ENVIRONMENT.md).

## Checks

```bash
# no third-party packages needed
python3 -I datasets/validate_datasets.py
shasum -a 256 -c datasets/eval/MANIFEST_SHA256.txt
python3 -I management_models/test_kg_models.py
python3 -I management_models/check_reproduction.py

# after ./setup_env.sh
source ./runtime_env.sh
"$KG_VENV/bin/python" -I check_runtime.py
"$KG_VENV/bin/python" -I -m pytest -q -p no:cacheprovider tests
```

`validate_datasets.py` can also check that the synthetic data contain none of a list of names supplied locally:
`KG_DENY_TERMS="name1,name2" python3 -I datasets/validate_datasets.py`.

## Rerunning the experiments

```bash
./run_experiments.sh              # tests, experiments A-F on the frozen set, screenshots
./run_experiments.sh --split dev  # development run
```

Each run writes a new folder `results/run_<UTC>/` with metrics, raw inputs and outputs, prompts, settings and
logs, and rewrites `results/LATEST.md`; restore the published summary with `git checkout results/LATEST.md`.
Decoding is greedy with seed 0 and model revisions are pinned; speech recognition on the Apple GPU may differ
slightly between runs. The supplementary cloud comparison needs the Claude Code command line tool and an
account: `"$KG_VENV/bin/python" -I experiments/run_all.py --cloud-comparison results/<run_id>`.

## Verification of this repository

The published copy was checked on 14 December 2026 on the tested environment above:

| Check | Result |
|---|---|
| Fresh installation with `setup_env.sh` from `requirements.lock.txt` | 92 / 92 packages at the pinned versions |
| `check_runtime.py` (packages, model revisions and file hashes, whisper checksum, browsers) | all checks passed |
| Test suite, offline | 46 / 46 passed |
| Local models, offline | Qwen2.5-7B-Instruct answered; multilingual-e5-base returned 768-dimensional vectors |
| Demonstration (`run_demo.sh`, models not loaded) | server healthy; interface rendered in headless Chromium without page errors |
| `validate_datasets.py` | 0 errors, 1 warning (query Q095: case MET-06 matches the filters but is not graded) |
| Frozen evaluation set manifest | 7 / 7 files unchanged |
| Management models, `check_reproduction.py` | 16 / 16 reference outputs reproduced |

Not checked: whisper inference (only its checksum), the full experiment suite (deliberately not rerun, so that the
frozen results stay the reported ones), model downloads from the network, other operating systems.

## Notes on this public copy

The repository was assembled from the research workspace by a script that copies the implementation, data and
results, excludes files and replaces local paths. Code logic, synthetic data and frozen results were not
changed.

- `REPOSITORY_MANIFEST/EXCLUDED_FILES.tsv` lists every excluded file with its size, the SHA-256 of the original and
  the reason: intermediate development runs, the generated demonstration state, local logs with machine paths or
  network addresses, raw cloud call logs with account metadata, and the media binaries of experiment C, which the
  experiment regenerates.
- `REPOSITORY_MANIFEST/REDACTED_FILES.tsv` lists every file in which local absolute paths were replaced by
  repository-relative paths or placeholders such as `<TMP>`, with the SHA-256 of the original and of the
  published file. In the three SQLite state databases the same replacement was made inside the tables.
- The deny list of `datasets/validate_datasets.py` is read from `KG_DENY_TERMS` instead of naming organisations in
  the code; names of real organisations were removed from two notes and from the generation rules.
- `runtime_env.sh` takes the base interpreter from `PATH` by default.
