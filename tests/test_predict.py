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


def test_unknown_names_are_explained(model_path):
    with pytest.raises(SystemExit, match="no-such-package"):
        predict.predict("no-such-package", model_path=model_path)
    with pytest.raises(SystemExit, match="not_a_feature"):
        predict.predict("requests", {"not_a_feature": 1}, model_path=model_path)


def test_a_missing_model_says_how_to_make_it(tmp_path):
    with pytest.raises(SystemExit, match="advisory_model run"):
        predict.predict("requests", model_path=tmp_path / "model.joblib")
