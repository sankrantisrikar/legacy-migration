import pytest

from lma import generator, harness, recorder, whatif
from lma.__main__ import main


def test_generator_is_reproducible_from_seed():
    assert generator.generate_orders(42, 600) == generator.generate_orders(42, 600)
    assert generator.generate_orders(42, 600) != generator.generate_orders(43, 600)


def test_committed_golden_master_matches_a_fresh_recording(records):
    assert len(records) >= 500
    assert recorder.run_legacy(generator.generate_orders(42, len(records))) == records


def test_golden_master_matches_for_migrated_modules(records):
    report = harness.replay(records)
    assert report.legacy_drift == 0
    assert report.mismatches == []
    for module in ("pricing", "shipping"):
        assert report.compared[module] == report.matches[module] > 500
        assert report.compared[module] + report.skipped[module] == len(records)


@pytest.mark.parametrize("change", sorted(whatif.WRONG_RULES))
def test_deliberate_wrong_change_is_caught(records, change):
    module = whatif.WRONG_RULES[change].module
    code = whatif.build_wrong(change)
    report = harness.replay(records, code.impls, code.validate)
    assert not report.ok
    assert report.mismatched_ids(module)
    assert {m["module"] for m in report.mismatches} == {module}
    first = report.mismatches[0]
    assert first["fields"] and first["input"] and first["legacy"] != first["modern"]


def test_fixing_the_tier_boundary_only_alters_orders_on_the_boundary(records):
    report = harness.replay(records, whatif.build_wrong("inclusive_tiers").impls)
    assert report.mismatches
    for m in report.mismatches:
        assert any(line["qty"] in (10, 50) for line in m["input"]["lines"])


def test_replay_command_exit_codes():
    assert main(["replay"]) == 0
    assert main(["replay", "--wrong-change", "inclusive_tiers"]) == 1


def test_diff_fields_names_the_differing_field():
    old = {"cost": 1.0, "lines": [{"net": 2.0}]}
    assert harness.diff_fields(old, {"cost": 1.5, "lines": [{"net": 2.0}]}) == ["cost"]
    assert harness.diff_fields(old, {"cost": 1.0, "lines": [{"net": 2.1}]}) == ["lines[0].net"]
