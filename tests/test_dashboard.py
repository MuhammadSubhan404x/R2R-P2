"""The dashboard matches the committed results and is not stale."""

import importlib.util
import json
from pathlib import Path

import pandas as pd

APP = Path(__file__).resolve().parents[1] / "app"
spec = importlib.util.spec_from_file_location("build_dashboard", APP / "build_dashboard.py")
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


def test_data_matches_committed_results():
    data = build.collect()
    packages = data["packages"]
    assert [p["rank"] for p in packages] == list(range(1, len(packages) + 1))
    assert all(len(p["new"]) == len(data["snapshots"]) for p in packages)
    assert len(data["quarters"]) == 6
    # six quarters of top-10 picks must reproduce the reported precision@10
    assert abs(sum(q["hits"] for q in data["quarters"]) / 60 - data["test"]["p10"]) < 1e-9


def test_committed_page_is_up_to_date():
    fresh = build.render(build.collect())
    assert "__DATA__" not in fresh
    for path in build.PAGES:
        assert path.read_text("utf-8") == fresh, f"{path.name}: run python app/build_dashboard.py"


def test_exported_model_reproduces_the_committed_results():
    data = build.collect()
    model = data["model"]
    out = APP.parent / "outputs"
    saved = pd.read_csv(out / "evaluation" / "forecast_latest.csv")
    saved = saved[saved.snapshot == data["asOf"]].set_index("package").risk_score
    latest = pd.read_csv(out / "panel" / "unlabelled_tier_a.csv")
    latest = latest[latest.snapshot == data["asOf"]]
    ours = pd.Series(build.score(model, latest), index=latest.package)
    assert (ours - saved).abs().max() < 2e-6

    report = json.loads((out / "evaluation" / "metrics.json").read_text("utf-8"))["test"]
    counts = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
    for p, y, *_ in data["heldOut"]:
        flagged = p >= model["threshold"]
        counts[("tp" if y else "fp") if flagged else ("fn" if y else "tn")] += 1
    assert counts == report["at_threshold"]["confusion_matrix"]
