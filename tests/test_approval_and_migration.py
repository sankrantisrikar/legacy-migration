import shutil

import pytest

from lma import approvals, switches
from lma.__main__ import main


@pytest.fixture
def spec_copy(tmp_path, monkeypatch):
    """Work on a copy of the specs so tests can edit them."""
    target = tmp_path / "specs"
    shutil.copytree(approvals.SPEC_DIR, target)
    monkeypatch.setattr(approvals, "SPEC_DIR", target)
    return target


def test_migration_refuses_without_approved_spec(capsys):
    assert approvals.get_status("pricing")["status"] == "draft"
    assert main(["migrate", "pricing"]) == 2
    assert "REFUSED" in capsys.readouterr().out
    assert switches.load_switches() == {}


def test_migration_refuses_a_rejected_spec():
    assert main(["reject", "pricing", "--by", "test-reviewer", "--note", "PRC-2 unclear"]) == 0
    assert main(["migrate", "pricing"]) == 2
    assert switches.load_switches() == {}


def test_migration_proceeds_after_approval_and_records_who():
    assert main(["approve", "shipping", "--by", "test-reviewer"]) == 0
    info = approvals.get_status("shipping")
    assert (info["status"], info["reviewer"]) == ("approved", "test-reviewer")
    assert main(["migrate", "shipping", "--mode", "shadow"]) == 0
    assert switches.load_switches() == {"shipping": "shadow"}
    assert approvals.get_status("pricing")["status"] == "draft"   # approval is per module


def test_editing_the_spec_voids_the_approval(spec_copy):
    main(["approve", "pricing", "--by", "test-reviewer"])
    assert approvals.get_status("pricing")["status"] == "approved"
    with (spec_copy / "pricing.md").open("a") as fh:
        fh.write("\n- **PRC-9** a rule added after sign-off\n")
    assert approvals.get_status("pricing")["status"] == "draft"
    assert main(["migrate", "pricing"]) == 2


def test_module_without_modern_code_cannot_be_migrated(spec_copy):
    (spec_copy / "tax.md").write_text("# Reviewed spec: tax\n")
    main(["approve", "tax", "--by", "test-reviewer"])
    assert main(["migrate", "tax"]) == 2


def test_rollback_needs_no_approval():
    main(["approve", "pricing", "--by", "test-reviewer"])
    main(["migrate", "pricing", "--mode", "modern"])
    assert main(["rollback", "pricing"]) == 0
    assert switches.load_switches() == {"pricing": "legacy"}
