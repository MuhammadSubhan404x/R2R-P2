# R2R Project 2: Forecasting Future Security Advisories

Which popular PyPI packages are more likely to receive a new security advisory in the next six
months? This project uses each package's advisory history and release activity to prioritise
packages for security review. Its data comes from the
[R2R project](https://github.com/AlishaFatima16/R2R).

## Team and ownership

| Component | Owner | Status |
|---|---|---|
| [Research design, data audit and leakage specification](docs/research_design_and_leakage.md) | Assigned to Alisha, written by [MuhammadSubhan404x](https://github.com/MuhammadSubhan404x) (Member B) | Complete |
| **Data pipeline and panel construction** | [MuhammadSubhan404x](https://github.com/MuhammadSubhan404x) (Member B) | Complete |
| Modelling, baselines and model selection (`advisory_model`) | Alisha (shared pipeline) and Iza Fatima, Member C (validation benchmark) | Complete |
| Evaluation, interpretation and project reporting | Alisha (shared evaluation) and Muhammad Talha Tahir, Member D (follow-up and reporting) | Complete |

**Start here:** [docs/research_design_and_leakage.md](docs/research_design_and_leakage.md) explains
the question, the timeline and which data is safe to use.
[docs/panel_and_feature_spec.md](docs/panel_and_feature_spec.md) defines every
column, the label, the leakage controls, how to use the panel, and its limits.
[docs/modelling_and_evaluation.md](docs/modelling_and_evaluation.md) explains the model stage,
and [outputs/evaluation/results.md](outputs/evaluation/results.md) holds the generated results.

## Headline result

On held-out snapshots 2024-Q1 to 2025-Q2 (Tier A, base rate 12.5%), the selected model reaches
PR-AUC 0.435 [95% CI 0.277, 0.577], ROC-AUC 0.842 and precision@10 of 0.50: about half of each
quarter's top 10 packages receive a new advisory. The cross-validated search chose an L1
logistic regression that uses only advisory history (mainly `adv_groups_total`, plus a small
weight on whether there has been any advisory), so it **ranks like the "count past advisories"
baseline**: release activity adds no measurable signal beyond advisory history.

## Validation-only comparison

Run `python -m advisory_model.benchmark` after installation to compare a fixed
grid against five historical rules on the shared training folds. See the
[Member C benchmark](docs/model_selection.md) for results and tests.
This writes to `outputs/validation/` and leaves the held-out evaluation untouched.

## Dashboard

**Live:** https://muhammadsubhan404x.github.io/R2R-P2/

Or open `app/dashboard.html` in any browser. It works offline and needs no server.

| Screen | What it does |
|---|---|
| Overview | How a decision is made, what to review first, advisories per year |
| Predict | Runs the fitted pipeline on a package's features, or on edited values |
| Pipeline | Follows one value through every scikit-learn step |
| Performance | Precision, recall, F1, confusion matrix, comparison and the train/test split |
| Packages | Search, filter and export the ranking |

The page applies the parameters in `app/model.json`. Tests check that this reproduces the saved
forecast scores and the reported confusion matrix. After retraining, refresh both files:

```powershell
python -m advisory_model run
python app/export_model.py
python app/build_dashboard.py
```

## Working together

- Work on your own branch and open a pull request into `main`.
- Do not edit `data/r2r_export/`: every build checks it against its checksums.
- Do not save files in `outputs/panel/`: each build replaces the whole folder. Use another folder,
  such as `outputs/models/` or `outputs/evaluation/`.
- Add the libraries you need to `pyproject.toml`.

## Build the panel

Requires Python 3.11 or newer. From this folder, in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
python -m advisory_panel build
python -m pytest
```

The build takes a few seconds, needs no network or database, and writes `outputs/panel/`. The
result is already included, so you can load it without building:

```python
from advisory_panel import feature_columns, load_panel
panel = load_panel()   # Tier A
```

## Run the model stage

After building the panel (above), from this folder:

```powershell
python -m advisory_model run
```

About 30 seconds. It reads the panel through `load_panel()` (checked against the build
manifest), runs the cross-validated search on the training snapshots only, then evaluates the
chosen model on the test snapshots, and writes `outputs/evaluation/` (`results.md`,
`metrics.json`, `cv_results.csv`, `forecast_latest.csv`, `figures/`) and
`outputs/models/model.joblib` (not committed). Runs are deterministic.

Then reload the saved Pipeline and score one row, optionally with changed values:

```powershell
python -m advisory_model.predict pillow
python -m advisory_model.predict requests --set adv_groups_total=12
```

Features that follow from a changed value are recalculated, and impossible rows are refused.

`requirements.txt` holds the exact library versions of the last run, to reproduce it.

| Path | Purpose |
|---|---|
| `config/model.toml` | Split dates, search size, seeds, top-k |
| `src/advisory_model/splits.py` | Purged expanding-window CV and the train/test/stress masks |
| `src/advisory_model/pipeline.py` | Imputer + signed log + scaler, then the model, in one Pipeline |
| `src/advisory_model/search.py` | `RandomizedSearchCV`, out-of-fold threshold |
| `src/advisory_model/baselines.py` | Prior, history and persistence baselines |
| `src/advisory_model/evaluate.py` | PR-AUC, precision@k, threshold metrics, package bootstrap |
| `src/advisory_model/cli.py`, `figures.py` | Orchestration, report and figures |
| `tests/test_model_*.py` | Leakage, purging, fold-only fitting and metric tests |

## Layout of the data pipeline

| Path | Purpose |
|---|---|
| `config/panel.toml` | First snapshot, label horizon, rejection limits |
| `data/r2r_export/` and its manifest | Checksummed copy of the R2R export. Do not edit |
| `src/advisory_panel/provenance.py` | Checksums, manifest, copying a new export |
| `src/advisory_panel/export.py` | Loading, record checks, rejection report |
| `src/advisory_panel/features.py` | Features of one package at one snapshot |
| `src/advisory_panel/panel.py` | Snapshots, entry dates, labels, final checks |
| `src/advisory_panel/spec.py` | Column definitions and feature groups |
| `src/advisory_panel/audit.py` | Audit of the raw fields: `python -m advisory_panel.audit` |
| `src/advisory_panel/output.py` | Deterministic, all-or-nothing writing; `load_panel` |
| `outputs/panel/` | The built panel |

## Using a newer R2R export

Delete `data/r2r_export/`, then copy the export from a commit of a local R2R clone:

```powershell
python -m advisory_panel vendor --repo ..\R2R --ref origin/main
python -m advisory_panel build
```

Run `git fetch` in the R2R clone first. The figures in the specification describe the current
export and need updating after a change.

## Member D · Evaluation and reporting — Muhammad Talha Tahir

**Does release activity help?** In Tier A, the validation-selected logistic regression found 30 positive package-quarters in 60 review slots. That matched the lifetime advisory count rule. Adding release features lowered average precision (AP) from 0.4731 to 0.4304 for logistic regression and from 0.4480 to 0.4057 for boosting. Both paired 95% intervals include zero, so these data do not establish a gain from adding release activity.

This follow-up uses [Member C's fixed benchmark](https://github.com/MuhammadSubhan404x/R2R-P2/tree/eb9c4c9e14713114a215715e4f966c429bf249be) on the same quarters as the [original analysis](outputs/evaluation/results.md). The earlier headline refers to the team's separate search. This comparison keeps the benchmark's unweighted estimators and validation choices fixed, including the nominated logistic model even though a history-only variant scored higher on the test period.

**Model card.** Each score prioritises a package for review over the next six months. Both families use 1,893 Tier A training rows through July 2023. The four purged folds yield 1,061 out-of-fold scores per variant. Member D refit the same logistic regression (`C=0.1`) and histogram boosting (7 leaves, learning rate 0.05) on history alone (`hist`), release activity alone (`rel`) and both (`all`). The combined fits reproduced Member C's out-of-fold scores within 1e-8. Each fitted variant uses its own validation F1 cutoff. The five rules use the training prior, any prior disclosure, cumulative count, 182-day persistence and 365-day count.

AP lift divides AP by prevalence. P@10 and R@10 average the six quarterly rankings, with ties ordered by package. Cutoffs in the tables are rounded for display. Intervals use 2,000 paired whole-package draws per tier, conditional on fitted scores. The small retrospective cohort, overlapping windows and incomplete disclosure records limit generalisation. A low score does not certify security. Tier B was chosen for high advisory volume. Sparse calibration bins are noisy, and the later stress period has a different base rate.

<!-- member-d:start -->
### Advisory disclosures from 2024-01-01 through 2025-04-01

The validation-selected model is **lr_all**. AP intervals use the 95% package bootstrap. NA indicates an undefined or unavailable value.

The team has previously reported this period. Treat this as follow-up analysis.

#### Tier A · primary

80 packages, 471 rows, 6 quarters, 59 positives (12.53%).

| Experiment | AP [95% CI] | Lift | ROC AUC | P@10 | R@10 | Brier | F1 |
|---|---|---|---|---|---|---|---|
| prior (≥ 0.5) | 0.1253 [0.0737, 0.1813] | 1.0000 | 0.5000 | 0.1167 | 0.1146 | 0.1131 | 0.0000 |
| ever (≥ 1) | 0.2908 [0.1791, 0.4058] | 2.3215 | 0.7987 | 0.3833 | 0.3976 | NA | 0.4636 |
| total (≥ 1) | 0.4354 [0.2687, 0.5796] | 3.4759 | 0.8418 | 0.5000 | 0.5172 | NA | 0.4636 |
| persistence (≥ 1) | 0.2518 [0.1240, 0.4088] | 2.0102 | 0.6658 | 0.4000 | 0.4199 | NA | 0.4211 |
| recent (≥ 1) | 0.4086 [0.2102, 0.5866] | 3.2622 | 0.7428 | 0.4667 | 0.4732 | NA | 0.4789 |
| lr_hist (≥ 0.1856) | 0.4731 [0.2984, 0.6381] | 3.7770 | 0.8357 | 0.5000 | 0.5188 | 0.0880 | 0.5091 |
| lr_rel (≥ 0.09335) | 0.2032 [0.1127, 0.3303] | 1.6225 | 0.6357 | 0.1833 | 0.1967 | 0.1088 | 0.3120 |
| lr_all (≥ 0.07961) | 0.4304 [0.2634, 0.6224] | 3.4362 | 0.7901 | 0.5000 | 0.5134 | 0.0921 | 0.4360 |
| hgb_hist (≥ 0.03982) | 0.4480 [0.2610, 0.6175] | 3.5762 | 0.8108 | 0.4167 | 0.4309 | 0.0885 | 0.4601 |
| hgb_rel (≥ 0.09663) | 0.1774 [0.0928, 0.3208] | 1.4161 | 0.5859 | 0.2333 | 0.2247 | 0.1118 | 0.2489 |
| hgb_all (≥ 0.1026) | 0.4057 [0.1746, 0.6030] | 3.2391 | 0.7486 | 0.3000 | 0.2970 | 0.0951 | 0.3933 |

The top ten captured 51.3% of positive packages on average over 6 eligible quarters. At the validation cutoff, the model flagged 46 positives and 106 negatives, missing 13 positives. Excluding 0 backfill-only positives gives AP 0.4304.

Later period 2025-07-01 to 2026-04-01 has prevalence 0.1719 and AP 0.6672.

Mean forecast probability was 9.9% against 12.5% observed. Brier loss was 0.0921.

lr_all minus lr_hist, ΔAP -0.0427 [-0.0850, 0.0175]. Added predictive value is uncertain.

hgb_all minus hgb_hist, ΔAP -0.0422 [-0.1591, 0.0361]. Added predictive value is uncertain.

[curves](outputs/evaluation/member_d/figures/A_curves.png) · [comparison](outputs/evaluation/member_d/figures/A_comparison.png) · [quarters](outputs/evaluation/member_d/figures/A_quarters.png) · [decisions](outputs/evaluation/member_d/figures/A_decisions.png) · [stress](outputs/evaluation/member_d/figures/A_stress.png) · [calibration](outputs/evaluation/member_d/figures/A_calibration.png)

#### Tier B · selected for high advisory counts

39 packages, 220 rows, 6 quarters, 89 positives (40.45%).

| Experiment | AP [95% CI] | Lift | ROC AUC | P@10 | R@10 | Brier | F1 |
|---|---|---|---|---|---|---|---|
| prior (≥ 0.5) | 0.4045 [0.2946, 0.5158] | 1.0000 | 0.5000 | 0.2833 | 0.1946 | 0.3558 | 0.0000 |
| ever (≥ 1) | 0.4183 [0.3039, 0.5418] | 1.0341 | 0.5276 | 0.3167 | 0.2127 | NA | 0.5745 |
| total (≥ 1) | 0.5306 [0.3284, 0.6912] | 1.3115 | 0.5411 | 0.5000 | 0.3245 | NA | 0.5745 |
| persistence (≥ 1) | 0.4914 [0.3416, 0.6314] | 1.2147 | 0.6318 | 0.5167 | 0.3513 | NA | 0.5683 |
| recent (≥ 1) | 0.6306 [0.4356, 0.7738] | 1.5587 | 0.6862 | 0.6500 | 0.4540 | NA | 0.5804 |
| lr_hist (≥ 0.1856) | 0.6127 [0.4170, 0.7599] | 1.5146 | 0.6229 | 0.5833 | 0.4056 | 0.2497 | 0.5888 |
| lr_rel (≥ 0.09335) | 0.3421 [0.2410, 0.4847] | 0.8456 | 0.3905 | 0.3167 | 0.2127 | 0.3565 | 0.2599 |
| lr_all (≥ 0.07961) | 0.5829 [0.3984, 0.7348] | 1.4408 | 0.6133 | 0.6167 | 0.4096 | 0.2648 | 0.5522 |
| hgb_hist (≥ 0.03982) | 0.5582 [0.3637, 0.7313] | 1.3798 | 0.6085 | 0.5500 | 0.3833 | 0.2624 | 0.5643 |
| hgb_rel (≥ 0.09663) | 0.3392 [0.2478, 0.4749] | 0.8384 | 0.3955 | 0.2833 | 0.1928 | 0.3668 | 0.2785 |
| hgb_all (≥ 0.1026) | 0.4470 [0.2817, 0.6246] | 1.1049 | 0.4922 | 0.4667 | 0.3375 | 0.3137 | 0.4167 |

The top ten captured 41.0% of positive packages on average over 6 eligible quarters. At the validation cutoff, the model flagged 74 positives and 105 negatives, missing 15 positives. Excluding 0 backfill-only positives gives AP 0.5829.

Later period 2025-07-01 to 2026-04-01 has prevalence 0.6154 and AP 0.6521.

Mean forecast probability was 26.7% against 40.5% observed. Brier loss was 0.2648.

lr_all minus lr_hist, ΔAP -0.0298 [-0.0751, 0.0280]. Added predictive value is uncertain.

hgb_all minus hgb_hist, ΔAP -0.1112 [-0.2059, -0.0097]. The interval supports an AP decrease on this cohort.

[curves](outputs/evaluation/member_d/figures/B_curves.png) · [comparison](outputs/evaluation/member_d/figures/B_comparison.png) · [quarters](outputs/evaluation/member_d/figures/B_quarters.png) · [decisions](outputs/evaluation/member_d/figures/B_decisions.png) · [stress](outputs/evaluation/member_d/figures/B_stress.png) · [calibration](outputs/evaluation/member_d/figures/B_calibration.png)

For the selected model, Tier B minus Tier A gives a prevalence difference of 0.2793 and an AP difference of 0.1524. Tier B is selection-biased. These descriptive differences cannot establish generalisation to PyPI.

[Intervals and valid draws](outputs/evaluation/member_d/tables/intervals.csv) · [Threshold counts](outputs/evaluation/member_d/tables/metrics.csv) · [Frozen inputs](outputs/evaluation/member_d/manifest.json)
<!-- member-d:end -->

<details>
<summary>Verification, reproducibility and score format</summary>

With Python 3.12, install from the repository root. The saved results work on the Member D branch alone. The check verifies the archived tables and README without reading any outcomes. The report command rebuilds the figures and marked section from those tables.

```powershell
python -m pip install -e ".[dev]"
python -m advisory_evaluation --check
python -m advisory_evaluation --report
python -m pytest -q
```

[Quarterly rankings](outputs/evaluation/member_d/tables/quarterly.csv) · [Ablations](outputs/evaluation/member_d/tables/ablation.csv) · [Calibration](outputs/evaluation/member_d/tables/calibration.csv) · [Later stress period](outputs/evaluation/member_d/tables/later.csv) · [Subset analysis](outputs/evaluation/member_d/tables/stress.csv)

The [manifest](outputs/evaluation/member_d/manifest.json) records the exact inputs, source revisions, thresholds and software for each stage. Only the optional score reconstruction needs Member C's benchmark source and original validation files. In an isolated working copy without archived results, use a separate Python 3.13 environment with `PYTHONPATH=src`, scikit-learn 1.6.1, pandas 2.2.3, numpy 2.2.6, scipy 1.15.3, joblib 1.5.1, packaging and threadpoolctl. Run `python -m advisory_evaluation.benchmark_scores`. This reproduces the original benchmark versions and checks the two combined models against the committed out-of-fold predictions. The evaluation stage uses the repository dependencies, including scikit-learn 1.10.0, in a separate environment. No fitted model files are required to view or verify the archive.

For a new, approved evaluation, place `predictions.csv` and `manifest.json` in `outputs/models/`. Supply one score for each (tier, snapshot, package, experiment) in the test and declared stress periods, without targets. CSV header follows.

```csv
tier,snapshot,package,experiment_id,split,score
```

Minimal manifest example below. Replace the illustrative model entries, thresholds and panel hash. Test and stress bounds are inclusive. Each validation fold records the last training snapshot, first validation snapshot and last validation snapshot.

```json
{
  "panel_sha256": "<64 lowercase hex digits>",
  "selection_complete": true, "thresholds_frozen": true, "test_frozen": true,
  "split": "purged_expanding",
  "folds": [["2019-07-01","2020-01-01","2020-10-01"],
            ["2020-07-01","2021-01-01","2021-10-01"],
            ["2021-07-01","2022-01-01","2022-10-01"],
            ["2022-07-01","2023-01-01","2023-07-01"]],
  "train_last": "2023-07-01", "test": ["2024-01-01","2025-04-01"],
  "stress": ["2025-07-01","2026-04-01"],
  "selected": "lr_both",
  "models": [
    {"id":"lr_hist","model_name":"LogisticRegression","feature_group":"history",
     "features":["adv_groups_total"],"kind":"probability","policy":"predefined","threshold":0.5},
    {"id":"lr_both","model_name":"LogisticRegression","feature_group":"combined",
     "features":["adv_groups_total","releases_total"],"kind":"probability",
     "policy":"validation","threshold":0.2}
  ]
}
```

Use `python -m advisory_evaluation --demo` for synthetic examples. The `--final` command reuses an existing archive. Preserve it with the README. The original team's results and Member C's validation files remain unchanged.

</details>
