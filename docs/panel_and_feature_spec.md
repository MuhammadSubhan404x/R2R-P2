# Panel and feature specification

Owner: Member B (data pipeline and panel construction). Pipeline version 0.1.0.

**Question the panel serves:** which popular PyPI packages are more likely to receive a new
security advisory in the next six months?

**One row** is one package at one quarter start. Its features describe the package strictly before
that moment; its label says whether a new advisory was published in the six months from it.

## 1. What is in the panel

| | Tier A (primary) | Tier B (selection-biased) |
|---|---|---|
| Labelled rows | 2,761 | 1,256 |
| Packages | 80 | 39 |
| Labelled snapshots | 42 (2016-01-01 to 2026-04-01) | 42 (same) |
| Positive rows | 245 (8.9%) | 374 (29.8%) |
| Rows without a label yet (2026-07-01, 2026-10-01) | 160 | 80 |

Tier B has 40 packages, but one first appears at 2026-07-01 and so has no labelled row.

**The base rate is not stable.** The share of positive Tier A rows is 4.5% in 2016, 7-8% in
2020-2023, 13% in 2024-2025 and 20% in 2026. A model validated on earlier years meets a very
different base rate in a late test period, so report lift next to PR-AUC, and expect calibration
to drift.

## 2. Input and provenance

The input is the export committed in the R2R repository (`dashboard/data`), commit
`cdeacdfc6b5ea622b0b963ec759cf9ba9e702858`, produced by pipeline run 11 at 2026-11-15T15:05:47Z.
A byte-for-byte copy is in `data/r2r_export/`.

`data/r2r_export.manifest.json` lists each file's size, SHA-256 and git blob id. Every build checks
all 124 files first and stops on a changed, missing or extra file. To confirm the copy against
upstream independently, compare `git_blob_sha1` with this, run in an R2R clone:

```powershell
git ls-tree -r cdeacdf dashboard/data
```

The copy is taken from git objects, not from a checked-out folder, because git on Windows rewrites
line endings and that changes every checksum. `.gitattributes` protects the copy here.

## 3. Definitions

| Term | Definition |
|---|---|
| Snapshot | 1 January, April, July or October, 00:00 UTC. |
| Entry date | First PyPI upload with a date. A package has rows from the first snapshot after it. |
| Advisory group | All OSV records of one issue (CVE, GHSA, PYSEC), linked through aliases by R2R. |
| Publication date of a group | Its earliest record that affects this package. |
| Feature window | Events with `time < snapshot`. |
| Label window | Events with `snapshot <= time < snapshot + 6 months`. |
| `label` | 1 if the label window contains at least one group's publication date. |

An event exactly on a snapshot belongs to the label, never to the features, so nothing is counted
on both sides or lost between them.

**Why groups and not records.** Most issues have both a GHSA and a PYSEC record. In 25% of groups
the first and last record are more than six months apart, so counting records would create "new"
advisories for issues that were already public.

**Why labels stop at 2026-04-01.** The 2026-07-01 window closes on 2027-01-01, after the export. A
0 there would only mean "not yet", so those rows are in separate files without target columns.

## 4. Columns

`outputs/panel/columns.csv` holds the same table in machine-readable form. "Empty" means the value
is undefined, which is not the same as zero. Empty shares are for Tier A.

### Keys, metadata and targets: never model inputs

| Column | Role | Meaning |
|---|---|---|
| `package` | key | Canonical package name |
| `snapshot` | key | Quarter start |
| `tier` | meta | A = most downloaded, B = chosen for many advisories |
| `selection_biased` | meta | 1 for Tier B |
| `package_entry` | meta | Entry date |
| `label_window_end` | meta | End of the label window, exclusive |
| `label` | target | The outcome to predict |
| `new_groups_in_window` | target | Number of groups behind the label |
| `new_groups_backfilled` | target | Of those, published 2+ calendar years after their CVE year |

### Feature group `advisory_history`

| Column | Meaning | Empty |
|---|---|---|
| `adv_groups_total` | Groups published so far | - |
| `adv_groups_last_182d` | Groups in the last 182 days | - |
| `adv_groups_last_365d` | Groups in the last 365 days | - |
| `adv_groups_last_730d` | Groups in the last 730 days | - |
| `has_prior_advisory` | 1 if there has ever been one | - |
| `days_since_last_advisory` | Days since the latest group | 71.7%, never had one |
| `adv_groups_per_year` | Total / age in years, age floored at one year | - |

### Feature group `release_maintenance`

| Column | Meaning | Empty |
|---|---|---|
| `package_age_days` | Days since the entry date | - |
| `releases_total` | Releases so far | - |
| `releases_last_90d` | Releases in the last 90 days | - |
| `releases_last_365d` | Releases in the last 365 days | - |
| `releases_change_365d` | Last 365 days minus the 365 before | 12.4%, under 730 days old |
| `days_since_last_release` | Days since the latest release | - |
| `median_release_gap_days_730d` | Median days between distinct release dates, last 730 days | 7.6%, fewer than two dates |
| `prerelease_share_365d` | Share of pre- and dev-releases, last 365 days | 7.9%, no releases |
| `new_major_versions_730d` | Final releases that raised the highest major version | - |
| `backport_releases_365d` | Final releases numbered below the highest version already out | - |

A release whose version is not valid PEP 440 (54 in the export) counts as a release but is ignored
by the last two features, which need to compare versions.

## 5. Leakage controls

1. **Unsafe fields are never read.** The loader reads only: package name and tier; release version,
   upload time and pre-release flag; group id and publication time.
2. **The future is removed first.** `compute_features` drops every event at or after the snapshot
   before calculating anything.
3. **The columns are fixed.** A build fails if the panel has any column not in the specification.

| Export field left out | Why it is unsafe |
|---|---|
| `yanked` (`y`) | State on export day; the export has no yank date |
| Affected-release count and severity (`a`, `s`) | Applies later advisories to old releases |
| Advisory severity, score, vector | Current values; a group takes the score of its worst record, which may be published later |
| Affected ranges, windows, `fixed_in`, fix days | Edited after publication; describe later fixes |
| `modified` | Later than publication by definition |
| `stats`, `packages.json` totals, `overview.json` | Whole-history totals (used only as control totals) |
| `dependencies` | Current graph only |
| `latest`, summary, licence, repository URL | Current metadata |

## 6. Bad data

One bad record is left out and listed in `rejections.csv` with its file, id, reason and detail.
Reasons reuse R2R's codes, plus `future_timestamp` and `no_entry_date`. For duplicates the earliest
record is kept.

An export that contradicts itself stops the build. This covers sample data, files from different
runs, a record count that differs from `packages.json`, and a group date that differs from
`advisories.json`. The build also stops if any package is rejected, or more than 1% of records.

**This export:** 21,715 records read, 137 rejected (0.6%). All 137 are releases without an upload
time, mostly old versions with no files left on PyPI. The most affected packages are dulwich and
ipython (25 each) and numpy (14); their early release counts are slightly low.

## 7. Output files (`outputs/panel/`)

| File | Content |
|---|---|
| `panel_tier_a.csv`, `panel_tier_b.csv` | Labelled panel |
| `unlabelled_tier_a.csv`, `unlabelled_tier_b.csv` | Latest snapshots, no target columns |
| `packages.csv` | Entry date, release and group counts. **Whole-history counts: not for modelling** |
| `advisory_groups.csv` | Every group and date behind the labels, for tracing a label |
| `columns.csv` | Column roles, feature groups, types |
| `rejections.csv` | Rejection report |
| `build_manifest.json` | Input commit and checksums, configuration, row counts, output checksums |

**Deterministic:** the same export, configuration and code give byte-identical files. No build time
is recorded.
**All or nothing:** files are written to a temporary folder that then replaces the old one. If
anything fails, the previous output stays.

## 8. How to use it (Members C and D)

```python
from advisory_panel import feature_columns, load_panel

panel = load_panel()                              # Tier A, checked against the build manifest
X, y = panel[feature_columns()], panel["label"]
history_only = feature_columns("advisory_history")  # one side of the ablation
tier_b = load_panel(tier="B")                     # must be asked for by name
to_forecast = load_panel(labelled=False)          # 2026-07-01 and 2026-10-01
```

- **Purging:** label windows last two quarters, so neighbouring snapshots share outcomes. For a
  validation or test block starting at snapshot `v`, train only on rows with
  `label_window_end <= v`.
- **Empty values** arrive as NaN. HistGradientBoosting accepts them; Logistic Regression needs an
  imputer fitted inside each training fold, ideally with missing-value indicators.
- **Rows of one package are not independent.** Resample whole packages for confidence intervals.
- **precision@10 and recall@10** should be computed per snapshot, then averaged: ranking all
  quarters together does not match the real use.
- **Backfill stress test:** 6 Tier A and 8 Tier B positives exist only because old CVEs were
  published late. Find them with `new_groups_backfilled == new_groups_in_window` where `label == 1`.

## 9. Limitations

- **The cohort is chosen with hindsight.** Tier A is the most downloaded in 2026, so packages that
  were popular earlier and faded are missing. Tier B was picked for its advisory count, which is
  close to the label; its rates say nothing about PyPI in general.
- **Publication date is not always when OSV users could see it.** PYSEC records carry dates going
  back to 2007, earlier than that database existed. History features therefore assume the
  disclosure was public on its stated date.
- **Late arrivals.** Advisories added after 2026-11-15 with an earlier date are missing, so the last
  labelled snapshots may be slightly under-counted.
- **Bulk imports look like events.** On 2021-10-12, 30 old CVEs were published at once for the OpenCV
  packages in Tier B.
- **Alias links are as of export day.** A link discovered later can merge two groups that looked
  separate at the time. The group keeps its earliest date, so this never moves an advisory into the
  past.
- **Deleted releases and the one withdrawn advisory** are not in the export.
- **No advisory does not mean secure.** The label measures disclosure, which also depends on how
  closely a package is examined.

## 10. Design choices

The [research design](research_design_and_leakage.md) was written after the panel. These choices
follow the project brief, and the first two are single settings in `config/panel.toml`.

| Choice | Reason |
|---|---|
| Panel starts 2016-01-01 | From here Tier A always has at least 41 packages and one positive per snapshot |
| Backfill means 2+ calendar years after the CVE year | Leaves out CVEs that simply cross a new year |
| Severity is not a feature | The export only has current severity |
| Look-back windows of 90, 182, 365 and 730 days | One quarter, the label horizon, one year, two years |
