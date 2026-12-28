"""The leakage specification, checked on the real export."""

import re
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from advisory_panel import audit
from advisory_panel.export import Advisory, Release, load_export
from advisory_panel.features import compute_features
from advisory_panel.panel import snapshots
from advisory_panel.provenance import verify_export

ROOT = Path(__file__).resolve().parents[1]
DOCUMENT = (ROOT / "docs" / "research_design_and_leakage.md").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def export():
    folder = ROOT / "data" / "r2r_export"
    return load_export(folder, verify_export(folder, ROOT / "data" / "r2r_export.manifest.json"))


def with_event(package, moment):
    """The package plus one invented release and advisory at the given moment."""
    return replace(
        package,
        releases=tuple(sorted((*package.releases, Release(moment, "999.0", False)),
                              key=lambda r: r.time)),
        advisories=tuple(sorted((*package.advisories, Advisory(moment, "CVE-2999-1")),
                                key=lambda a: a.published)))


def test_invented_future_events_change_no_feature_of_any_package(export):
    checked = 0
    for package in export.packages:
        for at in snapshots(audit.parse_time("2016-01-01T00:00:00Z"), export.generated_at)[::4]:
            if package.entry >= at:
                continue
            before = compute_features(package, at)
            for later in (at, at + timedelta(days=30)):
                assert compute_features(with_event(package, later), at) == before
            # The same event one second earlier is history, so the check above can fail.
            assert compute_features(with_event(package, at - timedelta(seconds=1)), at) != before
            checked += 1
    assert checked > 900


def test_every_raw_field_has_a_verdict():
    listed = set(re.findall(r"`((?:package|releases|advisories|stats|dependencies)\.\w+)`",
                            DOCUMENT.split("## 4.")[1].split("### ")[0]))
    listed.discard("advisories.json")
    assert listed == audit.raw_fields()


def test_the_document_quotes_the_current_audit():
    fields, scores = audit.field_audit(), audit.hindsight_test()
    for name in ("dated_releases_marked_affected", "marked_affected_before_any_advisory",
                 "groups_edited_over_30_days_later", "package_advisory_groups", "yanked_releases",
                 "releases_without_upload_time", "median_days_from_publication_to_last_edit"):
        assert f"{fields[name]:,}" in DOCUMENT, name
    for name in scores:
        ap, auc, zeros, positives = scores[name]
        assert f"| {ap:.3f} | {auc:.3f} | {zeros:,.0f} | {positives:.0f} |" in DOCUMENT, name
