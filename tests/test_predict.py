import math

import joblib
import pytest

from advisory_model import predict
from advisory_model.pipeline import build_pipeline
from advisory_panel import feature_columns, load_panel


@pytest.fixture(scope="module")
def model_path(tmp_path_factory):
    panel = load_panel(tier="A")
    train = panel[panel["snapshot"] <= "2023-07-01"]
    features = feature_columns()
    model = build_pipeline(features).fit(train[features], train["label"].astype(int))
    path = tmp_path_factory.mktemp("model") / "model.joblib"
    joblib.dump(model, path)
    return path


def test_the_reloaded_model_scores_one_package(model_path):
    row, probability = predict.predict("pillow", model_path=model_path)
    assert row.shape == (1, 17)
    assert 0 <= probability <= 1


def test_values_can_be_changed_to_make_a_new_row(model_path):
    row, _ = predict.predict("requests", {"adv_groups_total": 40}, model_path=model_path)
    assert row["adv_groups_total"].item() == 40


def test_features_that_follow_from_a_change_are_recalculated(model_path):
    row, _ = predict.predict("requests", {"adv_groups_total": 0}, model_path=model_path)
    assert row["has_prior_advisory"].item() == row["adv_groups_last_730d"].item() == 0
    assert row["adv_groups_per_year"].item() == 0
    assert math.isnan(row["days_since_last_advisory"].item())


@pytest.mark.parametrize(("changes", "message"), [
    ({"adv_groups_total": -5}, "negative"),
    ({"adv_groups_total": 2.5}, "whole number"),
    ({"adv_groups_total": math.nan}, "ordinary number"),
    ({"adv_groups_total": 0, "has_prior_advisory": 1}, "has_prior_advisory"),
    ({"adv_groups_total": 1}, "cannot be more than"),
    ({"adv_groups_per_year": 9}, "calculated from"),
    ({"prerelease_share_365d": 2}, "between 0 and 1"),
    ({"days_since_last_advisory": 30}, "at least 1"),
])
def test_impossible_rows_are_refused(model_path, changes, message):
    with pytest.raises(SystemExit, match=message):
        predict.predict("requests", changes, model_path=model_path)


def test_every_real_row_is_possible():
    for tier in "AB":
        for labelled in (True, False):
            panel = load_panel(tier=tier, labelled=labelled)[feature_columns()].astype(float)
            for row in panel.to_dict("records"):
                assert predict.problems(row) == []
                again = predict.apply_changes(row, {"releases_total": row["releases_total"]})
                assert again == pytest.approx(row, rel=1e-4, nan_ok=True)


def test_set_can_be_repeated(model_path, monkeypatch, capsys):
    seen = {}
    monkeypatch.setattr(predict, "predict", lambda package, changes: seen.update(changes)
                        or (load_panel(labelled=False)[feature_columns()].head(1), 0.5))
    predict.main(["requests", "--set", "adv_groups_total=0", "--set", "releases_last_90d=2"])
    assert seen == {"adv_groups_total": 0, "releases_last_90d": 2}


def test_unknown_names_are_explained(model_path):
    with pytest.raises(SystemExit, match="no-such-package"):
        predict.predict("no-such-package", model_path=model_path)
    with pytest.raises(SystemExit, match="not_a_feature"):
        predict.predict("requests", {"not_a_feature": 1}, model_path=model_path)


def test_a_missing_model_says_how_to_make_it(tmp_path):
    with pytest.raises(SystemExit, match="advisory_model run"):
        predict.predict("requests", model_path=tmp_path / "model.joblib")
