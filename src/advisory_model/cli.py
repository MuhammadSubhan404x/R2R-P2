"""Modelling and evaluation entry point.

    python -m advisory_panel build     # (data stage, owned separately) -> outputs/panel/
    python -m advisory_model run       # search on training pool -> held-out test evaluation

Writes outputs/evaluation/ (results.md, metrics.json, cv_results.csv, forecast_latest.csv,
figures/) and outputs/models/model.joblib.
"""

from __future__ import annotations

import argparse
import json
import platform
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.inspection import permutation_importance

from advisory_panel import feature_columns, load_panel

from . import figures
from .baselines import BASELINES, prior_scores
from .config import EVAL_DIR, MODEL_DIR, PANEL_DIR, load_config
from .evaluate import package_bootstrap_ci, ranking_metrics, threshold_metrics
from .search import f1_optimal_threshold, out_of_fold_scores, run_search
from .splits import PurgedExpandingWindowSplit, temporal_masks

FEATURE_SETS = {
    "advisory_history": feature_columns("advisory_history"),
    "release_maintenance": feature_columns("release_maintenance"),
    "all": feature_columns(),
}


def _write_json(obj, path: Path):
    path.write_text(json.dumps(obj, indent=2, default=str) + "\n", encoding="utf-8")


def _dates(series) -> list[str]:
    return [str(series.min().date()), str(series.max().date())]


def run(
    cfg: dict, panel_dir: Path = PANEL_DIR, eval_dir: Path = EVAL_DIR, model_dir: Path = MODEL_DIR
) -> dict:
    s, ev = cfg["splits"], cfg["evaluation"]
    k = ev["top_k"]
    (eval_dir / "figures").mkdir(parents=True, exist_ok=True)
    model_dir.mkdir(parents=True, exist_ok=True)

    pop = load_panel(panel_dir, tier=s["population"])  # checked against the build manifest
    masks = temporal_masks(pop, s)
    train = pop[masks["train"]].reset_index(drop=True)
    test = pop[masks["test"]].reset_index(drop=True)
    stress = pop[masks["stress"]].reset_index(drop=True)
    y_tr, y_te = train["label"].to_numpy(), test["label"].to_numpy()
    cv = PurgedExpandingWindowSplit(
        train["snapshot"], train["label_window_end"], s["cv_val_starts"], s["train_end"]
    )

    # ---- 1. model selection: cross-validated search on the training pool ONLY ----------
    searches = {}
    for name, feats in FEATURE_SETS.items():
        searches[name] = run_search(
            train,
            y_tr,
            feats,
            cv,
            cfg["search"]["n_iter"],
            cfg["search"]["scoring"],
            cfg["search"]["random_state"],
        )
        print(f"search[{name}]: best CV PR-AUC {searches[name].best_score_:.3f}")
    main = searches["all"]
    feats = FEATURE_SETS["all"]
    cv_table = pd.DataFrame(main.cv_results_)
    cv_table["model_type"] = cv_table["param_model"].map(lambda m: type(m).__name__)
    cv_table.drop(columns=["param_model", "params"]).sort_values("rank_test_score").to_csv(
        eval_dir / "cv_results.csv", index=False, lineterminator="\n"
    )

    # Decision threshold from out-of-fold CV predictions (never from the test set).
    oof_idx, oof_p = out_of_fold_scores(main.best_estimator_, train, y_tr, feats, cv)
    threshold = f1_optimal_threshold(y_tr[oof_idx], oof_p)
    model = main.best_estimator_
    joblib.dump(model, model_dir / "model.joblib")

    # ---- 2. held-out test: only after every choice above is final -----------------------
    def evaluate_block(df, est, f):
        y = df["label"].to_numpy()
        p = est.predict_proba(df[f])[:, 1]
        m = ranking_metrics(y, p, df["snapshot"], df["package"], k, probabilistic=True)
        m.update(package_bootstrap_ci(y, p, df["package"], ev["n_bootstrap"], ev["random_state"]))
        m["at_threshold"] = threshold_metrics(y, p, threshold)
        return m, p

    test_m, p_test = evaluate_block(test, model, feats)

    baselines = {
        "prior (constant)": ranking_metrics(
            y_te,
            prior_scores(y_tr, len(test)),
            test["snapshot"],
            test["package"],
            k,
            probabilistic=True,
        )
    }
    baseline_scores = {}
    for name, fn in BASELINES.items():
        sc = fn(test)
        baseline_scores[name] = sc
        baselines[name] = ranking_metrics(
            y_te, sc, test["snapshot"], test["package"], k, probabilistic=False
        )
        baselines[name].update(
            package_bootstrap_ci(y_te, sc, test["package"], ev["n_bootstrap"], ev["random_state"])
        )

    ablation = {}
    for name, srch in searches.items():
        m, _ = evaluate_block(test, srch.best_estimator_, FEATURE_SETS[name])
        ablation[name] = {
            "cv_pr_auc": float(srch.best_score_),
            "best_model": type(srch.best_estimator_.named_steps["model"]).__name__,
            "test_pr_auc": m.get("pr_auc"),
            "test_pr_auc_ci95": m["pr_auc_ci95"],
            "test_roc_auc": m.get("roc_auc"),
            f"test_precision_at_{k}": m[f"precision_at_{k}"],
        }

    # Stress tests: the 2026 spike, and positives that exist only because old CVEs were
    # published late (backfill), which history and activity features cannot anticipate.
    stress_m, _ = evaluate_block(stress, model, feats)
    backfill_only = (test["label"] == 1) & (
        test["new_groups_backfilled"] == test["new_groups_in_window"]
    )
    no_backfill = test[~backfill_only].reset_index(drop=True)
    no_backfill_m, _ = evaluate_block(no_backfill, model, feats)
    no_backfill_m["backfill_only_positives_removed"] = int(backfill_only.sum())

    tier_b = load_panel(panel_dir, tier="B")
    tb = tier_b[temporal_masks(tier_b, s)["test"]].reset_index(drop=True)
    tier_b_m = evaluate_block(tb, model, feats)[0] if 0 < tb["label"].sum() < len(tb) else {}

    # ---- 3. interpretation and forecast (not used for any decision) --------------------
    pi = permutation_importance(
        model,
        test[feats],
        y_te,
        scoring="average_precision",
        n_repeats=10,
        random_state=ev["random_state"],
        n_jobs=-1,
    )
    latest = load_panel(panel_dir, tier=s["population"], labelled=False)
    latest = latest.assign(risk_score=model.predict_proba(latest[feats])[:, 1])
    latest["rank_in_snapshot"] = (
        latest.groupby("snapshot")["risk_score"].rank(ascending=False, method="first").astype(int)
    )
    latest["flagged"] = (latest["risk_score"] >= threshold).astype(int)
    (
        latest.sort_values(["snapshot", "rank_in_snapshot"])[
            ["snapshot", "package", "risk_score", "rank_in_snapshot", "flagged"]
        ].to_csv(
            eval_dir / "forecast_latest.csv",
            index=False,
            float_format="%.6f",
            date_format="%Y-%m-%d",
            lineterminator="\n",
        )
    )

    best_params = {
        k2: (type(v).__name__ if k2 == "model" else v) for k2, v in main.best_params_.items()
    }
    results = {
        "population": f"Tier {s['population']}",
        "splits": {
            "train_rows": len(train),
            "train_positives": int(y_tr.sum()),
            "train_snapshots": _dates(train["snapshot"]),
            "test_rows": len(test),
            "test_positives": int(y_te.sum()),
            "test_snapshots": _dates(test["snapshot"]),
            "cv_folds": [
                {
                    "train_rows": int(len(a)),
                    "val_rows": int(len(b)),
                    "train_last": str(train["snapshot"].iloc[a].max().date()),
                    "val": _dates(train["snapshot"].iloc[b]),
                }
                for a, b in cv.split(train)
            ],
        },
        "best_model": {
            "cv_pr_auc": float(main.best_score_),
            "params": best_params,
            "threshold_from_oof_f1": threshold,
        },
        "test": test_m,
        "baselines_test": baselines,
        "ablation": ablation,
        "stress_test_2025Q3_2026Q2": stress_m,
        "test_without_backfill_only_positives": no_backfill_m,
        "tier_b_test_biased": tier_b_m,
        "permutation_importance": dict(
            sorted(
                {
                    f: {"mean": float(m_), "std": float(sd)}
                    for f, m_, sd in zip(
                        feats, pi.importances_mean, pi.importances_std, strict=False
                    )
                }.items(),
                key=lambda kv: -kv[1]["mean"],
            )
        ),
        "environment": {"python": platform.python_version(), "sklearn": sklearn.__version__},
    }
    _write_json(results, eval_dir / "metrics.json")

    fig = eval_dir / "figures"
    figures.pr_curves(
        y_te,
        {"model (all features)": p_test, **baseline_scores},
        float(y_te.mean()),
        fig / "pr_curves_test.png",
    )
    figures.calibration(y_te, p_test, fig / "calibration_test.png")
    imp = results["permutation_importance"]
    figures.importance(
        list(imp),
        [v["mean"] for v in imp.values()],
        [v["std"] for v in imp.values()],
        fig / "permutation_importance.png",
    )
    yr = pop.assign(year=pop["snapshot"].dt.year).groupby("year")["label"].mean()
    figures.base_rate_by_year(yr.index.to_numpy(), yr.to_numpy(), fig / "positive_rate_by_year.png")
    write_results_md(results, k, eval_dir / "results.md")
    print(f"test PR-AUC {test_m['pr_auc']:.3f} (base rate {test_m['base_rate']:.3f}) -> {eval_dir}")
    return results


def _f(x, d=3):
    return "—" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{d}f}"


def _ci(m, key="pr_auc_ci95"):
    ci = m.get(key)
    return f" [{_f(ci[0])}, {_f(ci[1])}]" if ci else ""


def write_results_md(r: dict, k: int, path: Path):
    t, sp = r["test"], r["splits"]
    lines = [
        "# Results (generated by `python -m advisory_model run`; do not edit by hand)",
        "",
        f"Population: {r['population']}. Train snapshots {sp['train_snapshots'][0]} to "
        f"{sp['train_snapshots'][1]} ({sp['train_rows']} rows, {sp['train_positives']} positive). "
        f"Test snapshots {sp['test_snapshots'][0]} to {sp['test_snapshots'][1]} "
        f"({sp['test_rows']} rows, {sp['test_positives']} positive).",
        "",
        f"Selected model: `{r['best_model']['params']['model']}`, CV PR-AUC "
        f"{_f(r['best_model']['cv_pr_auc'])}, threshold "
        f"{_f(r['best_model']['threshold_from_oof_f1'])} (chosen on out-of-fold CV predictions).",
        "",
        "## Held-out test vs baselines",
        "",
        f"| Scorer | PR-AUC [95% CI] | ROC-AUC | Brier | P@{k} | R@{k} |",
        "|---|---|---|---|---|---|",
    ]
    for name, m in [("**Model (all features)**", t)] + list(r["baselines_test"].items()):
        lines.append(
            f"| {name} | {_f(m.get('pr_auc'))}{_ci(m)} | {_f(m.get('roc_auc'))} | "
            f"{_f(m.get('brier'))} | {_f(m[f'precision_at_{k}'])} | {_f(m[f'recall_at_{k}'])} |"
        )
    a, cm = t["at_threshold"], t["at_threshold"]["confusion_matrix"]
    lines += [
        "",
        f"Base rate on test: {_f(t['base_rate'])} (the PR-AUC of a random ranking).",
        "",
        "## At the chosen threshold (test)",
        "",
        "| Precision | Recall | F1 | Balanced acc. | Accuracy | TP | FP | FN | TN |",
        "|---|---|---|---|---|---|---|---|---|",
        f"| {_f(a['precision'])} | {_f(a['recall'])} | {_f(a['f1'])} | "
        f"{_f(a['balanced_accuracy'])} | {_f(a['accuracy'])} | {cm['tp']} | {cm['fp']} | "
        f"{cm['fn']} | {cm['tn']} |",
        "",
        "## Ablation: does release activity add signal beyond advisory history?",
        "",
        "| Feature set | Best model | CV PR-AUC | Test PR-AUC [95% CI] | Test ROC-AUC "
        f"| Test P@{k} |",
        "|---|---|---|---|---|---|",
    ]
    for name, m in r["ablation"].items():
        lines.append(
            f"| {name} | {m['best_model']} | {_f(m['cv_pr_auc'])} | {_f(m['test_pr_auc'])}"
            f"{_ci(m, 'test_pr_auc_ci95')} | {_f(m['test_roc_auc'])} | "
            f"{_f(m[f'test_precision_at_{k}'])} |"
        )
    st, nb, b = (
        r["stress_test_2025Q3_2026Q2"],
        r["test_without_backfill_only_positives"],
        r["tier_b_test_biased"],
    )
    lines += [
        "",
        "## Stress tests",
        "",
        "| Block | Rows | Base rate | PR-AUC [95% CI] | ROC-AUC | Recall at threshold |",
        "|---|---|---|---|---|---|",
        f"| 2025-Q3 to 2026-Q2 (2026 advisory spike) | {st['n']} | {_f(st['base_rate'])} | "
        f"{_f(st.get('pr_auc'))}{_ci(st)} | {_f(st.get('roc_auc'))} | "
        f"{_f(st['at_threshold']['recall'])} |",
        "| Test without backfill-only positives "
        f"({nb['backfill_only_positives_removed']} removed) | "
        f"{nb['n']} | {_f(nb['base_rate'])} | {_f(nb.get('pr_auc'))}{_ci(nb)} | "
        f"{_f(nb.get('roc_auc'))} | {_f(nb['at_threshold']['recall'])} |",
    ]
    if b:
        lines.append(
            f"| Tier B test (selection-biased) | {b['n']} | {_f(b['base_rate'])} | "
            f"{_f(b.get('pr_auc'))}{_ci(b)} | {_f(b.get('roc_auc'))} | "
            f"{_f(b['at_threshold']['recall'])} |"
        )
    lines += [
        "",
        "## Permutation importance (test, drop in PR-AUC)",
        "",
        "| Feature | Mean | SD |",
        "|---|---|---|",
    ]
    for f_, v in r["permutation_importance"].items():
        lines.append(f"| {f_} | {_f(v['mean'], 4)} | {_f(v['std'], 4)} |")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="advisory_model")
    ap.add_argument("command", choices=["run"])
    ap.add_argument("--config", default=None)
    args = ap.parse_args(argv)
    run(load_config(args.config))


if __name__ == "__main__":
    main()
