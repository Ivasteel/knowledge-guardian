# Management models of the dissertation (Chapter 3)

Standard-library Python implementations of the management models used in Chapter 3 of the dissertation
"Business transformation management based on artificial intelligence" (specialty 073 "Management",
NTU "Kharkiv Polytechnic Institute"). Comments and outputs are in Ukrainian.

| File | Content |
|---|---|
| `kg_models.py` | Readiness of an enterprise for AI-based transformation (six components, baseline weights of the author), prioritisation of business processes, criticality of knowledge and risk of its loss, transformation effectiveness index, economic evaluation (NPV, payback) |
| `run_ch3.py` | Calculations of Chapter 3 for the illustrative enterprises A and B; writes `out/ch3_results.json` and `out/ch3_results_log.txt` |
| `expand_ch3.py` | Supplementary scenario calculations (alternatives, portfolio, regret, cost thresholds) from `out/ch3_results.json`; writes `out/v3/` |
| `practical_validation_v4.py` | Computational check of the method: the conditional IT company, enumeration of 27 completions of an incomplete readiness profile, added value of AI functions; writes `out/v4_validation/` |
| `test_kg_models.py` | Tests of the models |
| `check_reproduction.py` | Runs the three calculation scripts in order and compares all outputs with `reference/` |
| `reference/` | Outputs recorded for the dissertation (`v3/expand_log.txt` is the console output of `expand_ch3.py`; `two_factor_sensitivity.csv`, written by the current `expand_ch3.py`, has no recorded reference copy) |

All parameter values are illustrative values, scenario assumptions or calculations of the author based on
official statistics; none of them is data of a real enterprise. The readiness weights are baseline assumptions
of the author, not empirically validated weights.

```bash
python3 -I management_models/test_kg_models.py
python3 -I management_models/check_reproduction.py
```
