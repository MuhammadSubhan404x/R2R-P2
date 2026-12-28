"""Reload the saved Pipeline and score one row.

    python -m advisory_model.predict pillow
    python -m advisory_model.predict requests --set adv_groups_total=12 days_since_last_advisory=30

It starts from the package's newest feature row; --set changes values to make a new one. The
file holds the whole Pipeline, so imputing, log and scaling are applied exactly as in training.
Only load joblib files you made yourself: loading one can run code.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import joblib
import pandas as pd

from advisory_panel import load_panel

from .config import EVAL_DIR, MODEL_DIR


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
    for name, value in (changes or {}).items():
        if name not in features:
            raise SystemExit(f"{name} is not a feature. Choose from: {', '.join(features)}")
        row[name] = float(value)
    return row, float(model.predict_proba(row)[0, 1])


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("package")
    parser.add_argument("--set", nargs="*", default=[], metavar="FEATURE=VALUE")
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
