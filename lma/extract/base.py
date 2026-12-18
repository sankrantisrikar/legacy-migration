"""Rule extraction interface. One module at a time, two implementations."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

ROOT = Path(__file__).resolve().parent.parent.parent
LEGACY_SOURCE = ROOT / "legacy" / "ordmgr.py"
SPEC_DIR = ROOT / "specs"

# Which legacy functions make up each business module.
MODULE_MAP: dict[str, list[str]] = {
    "pricing": ["PriceLine", "calc_order_price", "rnd2", "trunc2"],
    "shipping": ["ship_cost"],
    "tax": ["calc_tax"],
    "inventory": ["reserve_stock", "release_stock"],
    "status": ["set_status", "do_event"],
}


class RuleExtractor(Protocol):
    name: str

    def extract(self, module: str) -> str:
        """Return a draft spec for one module as Markdown."""
        ...


def write_draft(module: str, markdown: str, suffix: str = "draft") -> Path:
    SPEC_DIR.mkdir(exist_ok=True)
    path = SPEC_DIR / f"{module}.{suffix}.md"
    path.write_text(markdown)
    return path
