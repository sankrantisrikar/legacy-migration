"""Generated orders, the mutation check and the explanation of a mismatch."""
import ast

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from lma import explain, generated, harness, mutation, recorder, variants, whatif
from lma.modern import service

LINES = st.fixed_dictionaries({
    "sku": st.sampled_from(["A100", "D500", "Z999"]),
    "qty": st.integers(-2, 1200) | st.sampled_from([10, 50, 100]),
    "price": st.floats(-1000, 100_000, allow_nan=False) | st.sampled_from([0.125, 1.15, 12.5, 15.0]),
    "weight": st.floats(0, 1000, allow_nan=False) | st.sampled_from([0.57, 1.0, 30.0])})
ORDERS = st.fixed_dictionaries({
    "id": st.just("H-1"), "lines": st.lists(LINES, max_size=6),
    "region": st.sampled_from(["NR", "SR", "EA", "WE", "IS"]) | st.none() | st.text(max_size=4),
}, optional={
    "cust_type": st.sampled_from(["GOLD", "SILVER", "STAFF"]) | st.none() | st.text(max_size=4),
    "promo": st.sampled_from(["SAVE10", " WELCOME5\t", "\u00a0BULK7", "save10"]) | st.none() | st.text(max_size=8),
    "ship": st.sampled_from(["STD", "EXP", "PKP"]) | st.none() | st.text(max_size=4)})


@settings(max_examples=2000, deadline=None, derandomize=True)
@given(ORDERS)
def test_property_old_and_new_agree_on_any_well_formed_order(order):
    """A second generator, independent of lma.generated, with full-precision floats and any text."""
    report = harness.replay(recorder.run_legacy([order]))
    assert report.ok, report.mismatches


@pytest.mark.parametrize("kind", ["plain", "boundary"])
def test_generated_orders_match_and_are_reproducible(kind):
    result = generated.compare(kind, 7, 3000, variants.build())
    assert set(result["mismatches"].values()) == {0}
    assert generated.record_orders(kind, 7, 50) == generated.record_orders(kind, 7, 50)


def test_boundary_orders_really_reach_every_edge():
    hits = generated.edges_hit(generated.record_orders("boundary", 7, 3000))
    assert len(hits) == 6 and min(hits.values()) > 0


def test_mutation_control_run_is_clean_and_uses_the_mutant_path(records):
    assert not mutation.catches(records, mutation.control())


def test_every_mutant_is_different_code_and_leaves_the_files_alone():
    before = {name: (variants.MODERN_DIR / f"{name}.py").read_text() for name in variants.FILES}
    made = list(mutation.mutants())
    originals = {name: ast.unparse(ast.parse(text)) for name, text in before.items()}
    assert len(made) > 100 and all(m.source != originals[m.file] for m in made)
    assert len({(m.file, m.source) for m in made}) == len(made)
    assert before == {name: (variants.MODERN_DIR / f"{name}.py").read_text() for name in variants.FILES}


def test_reason_text_mutants_missed_by_the_replay_change_the_reasons(records):
    """They survive the comparison because legacy records no reason. The wording test sees them."""
    rejected = [r["input"] for r in records if r["output"]["status"] == "REJECTED"]
    missed = [m for m in mutation.mutants(("validation",)) if not mutation.catches(records, mutation.build(m))]
    assert len(missed) == 4
    for mutant in missed:
        code = mutation.build(mutant)
        assert any(code.validate(order) != service.validate(order) for order in rejected), mutant.name


def test_a_variant_does_not_leak_into_the_real_code(records):
    broken = whatif.build_wrong("bill_exact_kg")
    order = records[0]["input"]
    assert broken.impls["shipping"](order) != service.ship(order) == records[0]["output"]["shipping"]


@pytest.mark.parametrize("name", sorted(whatif.WRONG_RULES))
def test_code_diff_shows_the_changed_lines(name):
    diff = whatif.code_diff(name)
    assert diff["lines"] and all(line["old"] != line["new"] for line in diff["lines"])


def test_every_rule_in_the_specs_has_a_wrong_version():
    assert {wrong.rule for wrong in whatif.WRONG_RULES.values()} == set(explain.rule_texts())


def test_two_broken_rules_at_once_are_both_named(records):
    text = whatif.changed_source("inclusive_tiers").replace('.strip()', '.strip().upper()')
    code = variants.build({"pricing": text})
    groups = explain.group_by_rule(harness.replay(records, code.impls).mismatches)
    assert {"PRC-1", "PRC-3"} <= {group["rule"] for group in groups[:3]}


def test_a_mistake_outside_the_catalogue_is_not_given_a_name(records):
    text = variants.source("pricing").replace("small_order_fee: float = 3.5", "small_order_fee: float = 4.5")
    groups = explain.group_by_rule(harness.replay(records, variants.build({"pricing": text}).impls).mismatches)
    assert [group["rule"] for group in groups] == [explain.UNKNOWN]


def test_rows_put_the_first_difference_nearest_the_cause(records):
    code = whatif.build_wrong("inclusive_tiers")
    first = harness.replay(records, code.impls).mismatches[0]
    rows = explain.rows(first["module"], first["input"], first["legacy"], first["modern"])
    different = [row["label"] for row in rows if not row["same"]]
    assert "discount type" in different[0] and different[-1] == "Subtotal"
