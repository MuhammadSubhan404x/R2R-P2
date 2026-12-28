"""Audit the raw export: which fields it has, and how much the unsafe ones know about the future.

    python -m advisory_panel.audit

docs/research_design_and_leakage.md quotes these numbers. The label comparison uses only
training snapshots, so the audit never looks at a test outcome.
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from statistics import median

import pandas as pd

from .export import parse_time
from .output import load_panel

ROOT = Path(__file__).resolve().parents[2]
EXPORT = ROOT / "data" / "r2r_export"
TRAIN_END = "2023-07-01"  # config/model.toml: last training snapshot


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def packages() -> list[dict]:
    return [_read(path) for path in sorted((EXPORT / "packages").glob("*.json"))]


def raw_fields() -> set[str]:
    """Every field of the per-package files, as section.field."""
    found: set[str] = set()
    for payload in packages():
        for section in ("package", "stats", "dependencies"):
            found |= {f"{section}.{name}" for name in payload.get(section) or {}}
        for section in ("releases", "advisories"):
            found |= {f"{section}.{name}" for record in payload[section] for name in record}
    return found


def field_audit() -> dict:
    """What the unsafe fields contain that was not known at the time of the event."""
    result: Counter = Counter()
    edited_after = []
    for payload in packages():
        dated = [r for r in payload["releases"] if r["t"]]
        result["releases"] += len(payload["releases"])
        result["releases_without_upload_time"] += len(payload["releases"]) - len(dated)
        result["yanked_releases"] += sum(bool(r["y"]) for r in payload["releases"])
        first = min((a["published"] for a in payload["advisories"]), default=None)
        for release in dated:
            result["dated_releases_marked_affected"] += bool(release["a"])
            # Uploaded before the package had any advisory, so the mark came from the future.
            result["marked_affected_before_any_advisory"] += bool(
                release["a"] and first and release["t"] < first)
        for advisory in payload["advisories"]:
            result["package_advisory_groups"] += 1
            if advisory.get("modified"):
                gap = parse_time(advisory["modified"]) - parse_time(advisory["published"])
                edited_after.append(gap.days)
                result["groups_edited_over_30_days_later"] += gap.days > 30

    return dict(result) | {"median_days_from_publication_to_last_edit": median(edited_after)}


def average_precision(label: pd.Series, score: pd.Series) -> float:
    """Average precision with tied scores handled as one group, as scikit-learn does."""
    groups = label.groupby(score).agg(["sum", "count"]).sort_index(ascending=False)
    precision = groups["sum"].cumsum() / groups["count"].cumsum()
    return float((precision * groups["sum"]).sum() / groups["sum"].sum())


def roc_auc(label: pd.Series, score: pd.Series) -> float:
    ranks, positives = score.rank(), int(label.sum())
    negatives = len(label) - positives
    return float((ranks[label == 1].sum() - positives * (positives + 1) / 2)
                 / (positives * negatives))


def hindsight_test() -> pd.DataFrame:
    """On training rows, compare advisories known at the snapshot with export-day totals."""
    panel = load_panel()
    train = panel[panel["snapshot"].astype(str) <= TRAIN_END]
    label = train["label"].astype(int)
    totals = {p["package"]["name"]: p["stats"]["advisories"] for p in packages()}
    scores = {"known at the snapshot": train["adv_groups_total"].astype(int),
              "export-day total": train["package"].map(totals).astype(int)}
    return pd.DataFrame({name: {
        "average precision": average_precision(label, score),
        "ROC-AUC": roc_auc(label, score),
        "rows with count 0": int((score == 0).sum()),
        "positives among them": int(label[score == 0].sum()),
    } for name, score in scores.items()})


def main() -> None:
    print(f"{len(packages())} packages, {len(raw_fields())} raw fields\n\nUnsafe fields")
    for name, value in field_audit().items():
        print(f"  {name:<45} {value:,}")
    print("\nAdvisory count as a score, training rows only")
    print(hindsight_test().to_string(float_format="{:.3f}".format))


if __name__ == "__main__":
    main()
