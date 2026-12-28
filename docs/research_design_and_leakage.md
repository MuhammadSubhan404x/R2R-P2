# Research design, data audit and leakage specification

Written by [MuhammadSubhan404x](https://github.com/MuhammadSubhan404x) (Member B) on 2026-12-28 to
complete a component first assigned to Alisha. It was written after the pipeline and the results:
it records the design the code already follows and adds a measured audit of the raw data. It did
not change the panel, the model or any result.

## 1. Question

**Which popular PyPI packages are more likely to receive a new security advisory in the next six
months?** The research question behind it is whether release and maintenance activity adds useful
signal beyond a package's advisory history.

| Choice | Decision | Reason |
|---|---|---|
| Unit | One package at one quarter start | A team can review its packages every quarter |
| Target | At least one new advisory group in the next six months | Yes or no is what a review list needs |
| Main metric | PR-AUC, with precision@10 and recall@10 | Positives are rare: 6.6% in training, 12.5% in the test period |
| Baselines | Constant prior, past advisory count, advisory in the last 182 days | A model is only useful if it beats simple counting |

A score ranks packages for review. It does not show that a package is secure or insecure.

## 2. Timeline

```
      features: everything before the snapshot        label: [snapshot, snapshot + 6 months)
 ----------------------------------------------------|------------------------------|---------->
 first upload                                     snapshot                   label_window_end
```

- **Snapshot:** 1 January, April, July or October, 00:00 UTC, from 2016-01-01.
- **Features** use events with `time < snapshot`. **Labels** use `snapshot <= time < window end`.
  An event exactly on the snapshot belongs to the label only.
- **Advisory group:** the CVE, GHSA and PYSEC records of one issue, dated at the earliest record.
  Of 1,307 groups, 333 have records more than 182 days apart. Counting records would report those
  issues as "new" a second time.
- **Open windows:** 2026-07-01 and 2026-10-01 have no label, because their six months end after the
  export of 2026-11-15.

| Block | Snapshots | Rule |
|---|---|---|
| Training | 2016-Q1 to 2023-Q3 | Four expanding folds for validation |
| Purged | 2023-Q4 | Its label window reaches into the test period |
| Test | 2024-Q1 to 2025-Q2 | Not used to choose a model or threshold |
| Stress test | 2025-Q3 to 2026-Q2 | Reported separately, because advisories rose sharply in 2026 |

## 3. Cohort

| | Tier A (primary) | Tier B (separate) |
|---|---|---|
| Packages | 80 | 40 |
| Chosen for | Downloads | Many advisories |
| Used for training | Yes | Never |

A package joins at the first snapshot after its first dated upload, so Tier A grows from 41
packages in 2016 to 80 in 2026.

**Selection bias.** Tier B was chosen by something close to the label, so its scores say nothing
about PyPI in general. Tier A has a milder form: it lists the most downloaded packages of 2026, so
packages that were popular in 2016 and later faded are missing.

## 4. Data audit

The per-package files have 44 fields. A field is **safe** only if its value was already fixed at
the time of the event it describes. Seven are safe, and they are the only ones the loader reads into
the panel. (`packages.json` totals and `advisories.json` dates are read only as cross-checks.)

| Fields | Verdict | Reason |
|---|---|---|
| `package.name`, `package.tier` | Safe | Identity and cohort. The tier is never a model input |
| `releases.v`, `releases.t`, `releases.p` | Safe | Version, upload time and pre-release flag, set at upload |
| `advisories.id`, `advisories.published` | Safe | Group and its earliest publication time |
| `releases.y` | Unsafe | Yanked on export day, with no date (206 releases) |
| `releases.a`, `releases.s` | Unsafe | Later advisories marked on old releases |
| `advisories.level`, `advisories.score`, `advisories.vector`, `advisories.sev_type` | Unsafe | Current severity, with no history of earlier values |
| `advisories.modified` | Unsafe | Always later than the event |
| `advisories.windows`, `advisories.ranges`, `advisories.git_ranges`, `advisories.exposed`, `advisories.n_exposed`, `advisories.fixed_in` | Unsafe | Affected versions and fixes, which are edited after publication |
| `advisories.ids`, `advisories.aliases` | Unsafe | Links as known on export day |
| `advisories.summary` | Unsafe | Current text, which may have been rewritten |
| `stats.releases`, `stats.advisories`, `stats.records`, `stats.affected_releases`, `stats.share_affected`, `stats.max_level`, `stats.median_fix_days`, `stats.fix_windows`, `stats.latest_affected`, `stats.first_release`, `stats.last_release` | Unsafe | Totals over the whole history, including the future |
| `dependencies.release`, `dependencies.source`, `dependencies.total`, `dependencies.items` | Unsafe | Dependencies of the latest release only |
| `package.display`, `package.summary`, `package.repo_url`, `package.license`, `package.latest` | Unsafe | Current metadata |

### How much would the unsafe fields leak?

Run `python -m advisory_panel.audit` to reproduce these numbers.

- **Affected marks come from the future.** 10,923 dated releases are marked as affected. 4,715 of
  them were uploaded before their package had any advisory. `requests` 0.2.0 is one: it was
  uploaded in 2011, and the first `requests` advisory came in 2014.
- **Advisories keep changing.** 1,024 of 1,331 package advisories were edited more than 30 days
  after publication. The median time to the last edit is 247 days.
- **Export-day totals give answers away.** The table uses the advisory count alone as a score, on
  the 1,893 training rows.

| Advisory count used | Average precision | ROC-AUC | Rows with count 0 | Positives among them |
|---|---|---|---|---|
| Known at the snapshot (what we use) | 0.296 | 0.771 | 1,417 | 37 |
| Export-day total (leaks) | 0.304 | 0.863 | 914 | 0 |

With the export-day total, a count of zero means "will never have an advisory", so 914 rows are
ruled out without one mistake. With the count known at the time, 37 of the 124 positives are a
package's first advisory, and the model has to face that. Average precision hardly moves, so a leak
like this could go unnoticed if only the main metric were checked.

## 5. Feature groups

| Group | Features | Question it answers |
|---|---|---|
| `advisory_history` | 7 | Do past advisories predict new ones? |
| `release_maintenance` | 10 | Does release activity add anything? |

Training once on each group and once on both answers the research question directly. Every feature
is defined in [panel_and_feature_spec.md](panel_and_feature_spec.md).

## 6. Leakage rules and the tests that check them

| Rule | Test |
|---|---|
| Future events never change a feature | `test_leakage.py`: invented future releases and advisories are added to every real package |
| An event on the snapshot is not history | `test_features.py`: `test_event_exactly_at_the_snapshot_is_not_history` |
| Unsafe fields cannot change the panel | `test_build.py`: `test_hindsight_fields_cannot_change_the_panel` |
| Every raw field has a verdict in section 4 | `test_leakage.py`: fails if an export has a field this document does not list |
| The panel has only the specified columns | `test_panel.py`: `test_columns_are_exactly_the_specified_ones` |
| Only complete windows are labelled | `test_panel.py`: `test_only_fully_observed_windows_are_labelled` |
| Training labels end before validation starts | `test_model_splits.py`: `test_no_training_label_window_reaches_validation` |
| Preprocessing is fitted on training folds only | `test_model_pipeline.py`: `test_scaler_is_fitted_on_training_fold_only` |

## 7. Limitations

- **Hindsight in the cohort.** Both tiers were chosen with 2026 knowledge (section 3).
- **Dates are taken as stated.** Some PYSEC records carry dates older than that database, so the
  history may include advisories that OSV users could not see yet.
- **Alias links are current.** The links between records are as of export day. A group keeps its
  earliest date, so a late link cannot add an advisory to the past, but it can merge two issues
  that looked separate then.
- **137 releases have no upload time** and are left out, so a few early release counts are low.
- **The label measures disclosure.** Closely examined packages get more advisories, and a package
  without one is not proven secure.
- **Few positives.** The training rows have 124 and the test period has 59, so confidence intervals
  are wide.
