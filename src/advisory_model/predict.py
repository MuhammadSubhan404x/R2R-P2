"""Reload the saved Pipeline and score one row.

    python -m advisory_model.predict pillow
    python -m advisory_model.predict requests --set adv_groups_total=12 releases_last_365d=20

It starts from the package's newest feature row; --set changes values to make a new one. Features
that follow from another one are recalculated, and impossible rows are refused. The file holds the
whole Pipeline, so imputing, log and scaling are applied exactly as in training.
Only load joblib files you made yourself: loading one can run code.
"""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path

import joblib
import pandas as pd

from advisory_panel import load_panel
from advisory_panel.features import DAYS_PER_YEAR

from .config import EVAL_DIR, MODEL_DIR

HISTORY = [(182, "adv_groups_last_182d"), (365, "adv_groups_last_365d"),
           (730, "adv_groups_last_730d")]
FRACTIONAL = {"adv_groups_per_year", "median_release_gap_days_730d", "prerelease_share_365d"}
# Each count can be at most the next one: a shorter window lies inside a longer one.
NESTED = [["adv_groups_last_182d", "adv_groups_last_365d", "adv_groups_last_730d",
           "adv_groups_total"],
          ["releases_last_90d", "releases_last_365d", "releases_total"],
          ["backport_releases_365d", "releases_last_365d"],
          ["new_major_versions_730d", "releases_total"],
          ["days_since_last_release", "package_age_days"]]


def problems(row: dict[str, float]) -> list[str]:
    """Why no real package could have this feature row. Empty if it is possible."""
    found = []
    for name, value in row.items():
        if math.isnan(value):
            continue
        if value < 0 and name != "releases_change_365d":
            found.append(f"{name} cannot be negative")
        elif name not in FRACTIONAL and value != int(value):
            found.append(f"{name} must be a whole number")
    if row["prerelease_share_365d"] > 1:
        found.append("prerelease_share_365d is a share, so it must be between 0 and 1")
    if found:
        return found
    for names in NESTED:
        for small, large in zip(names, names[1:], strict=False):
            if row[small] > row[large]:
                found.append(f"{small} ({row[small]:g}) cannot be more than {large} "
                             f"({row[large]:g})")
    if row["has_prior_advisory"] != (row["adv_groups_total"] > 0):
        found.append("has_prior_advisory must be 1 if adv_groups_total is above 0, and 0 if not")
    days = row["days_since_last_advisory"]
    if math.isnan(days) == (row["adv_groups_total"] > 0):
        found.append("days_since_last_advisory is needed if there is an advisory, "
                     "and must be left out if there is none")
    for length, name in HISTORY:
        if days < length and row[name] == 0:
            found.append(f"{name} must be at least 1 when the last advisory was {days:g} days ago")
        if days > length and row[name] > 0:
            found.append(f"{name} must be 0 when the last advisory was {days:g} days ago")
    return found


def apply_changes(row: dict[str, float], changes: dict[str, float]) -> dict[str, float]:
    """Set the changed values, recalculate what follows from them, and refuse impossible rows."""
    for name, value in changes.items():
        if name not in row:
            raise SystemExit(f"{name} is not a feature. Choose from: {', '.join(row)}")
        if not math.isfinite(value):
            raise SystemExit(f"{name} must be an ordinary number")
    row = row | changes
    total = row["adv_groups_total"]
    years = max(row["package_age_days"] / DAYS_PER_YEAR, 1.0)
    derived = {"has_prior_advisory": float(total > 0), "adv_groups_per_year": total / years}
    if total == 0:
        derived |= {name: 0.0 for _, name in HISTORY} | {"days_since_last_advisory": math.nan}
    if changes:
        row |= {name: value for name, value in derived.items() if name not in changes}
    found = problems(row)
    if "adv_groups_per_year" in changes and not math.isclose(
            row["adv_groups_per_year"], derived["adv_groups_per_year"], rel_tol=1e-3):
        found.append("adv_groups_per_year is calculated from adv_groups_total and "
                     "package_age_days: change those instead")
    if found:
        raise SystemExit("This row is impossible:\n- " + "\n- ".join(found))
    return row


def predict(
    package: str, changes: dict[str, float] | None = None,
    model_path: Path = MODEL_DIR / "model.joblib",
) -> tuple[pd.DataFrame, float]:
    """The feature row that was scored, and its probability of a new advisory."""
    if not Path(model_path).exists():
        raise SystemExit(f"{model_path} not found. Create it with: python -m advisory_model run")
    model = joblib.load(model_path)
    features = list(model.feature_names_in_)

    panel = load_panel(tier="A", labelled=False)
    rows = panel[panel["package"] == package].sort_values("snapshot")
    if rows.empty:
        raise SystemExit(f"{package} is not one of the {panel['package'].nunique()} packages")
    row = rows.tail(1)[features].astype(float)
    values = apply_changes(row.iloc[0].to_dict(), changes or {})
    row = pd.DataFrame([values], index=row.index, columns=features)
    return row, float(model.predict_proba(row)[0, 1])


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("package")
    parser.add_argument("--set", nargs="+", action="extend", default=[], metavar="FEATURE=VALUE")
    args = parser.parse_args(argv)
    try:
        changes = {name: float(value) for name, value in (item.split("=") for item in args.set)}
    except ValueError:
        parser.error("--set needs FEATURE=NUMBER, for example adv_groups_total=12")

    row, probability = predict(args.package, changes)
    metrics = json.loads((EVAL_DIR / "metrics.json").read_text(encoding="utf-8"))
    threshold = metrics["best_model"]["threshold_from_oof_f1"]
    print(row.T.to_string(header=False))
    print(f"\nrisk score {probability:.3f}, threshold {threshold:.3f}")
    print("review first" if probability >= threshold else "not flagged")
    # class_weight="balanced" raises the scores, so they rank packages well but are not
    # calibrated probabilities.


if __name__ == "__main__":
    main()
