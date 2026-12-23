"""Strangler router: per-module switch between legacy and modern code."""
from __future__ import annotations

from typing import NamedTuple

from lma import adapters
from lma.shadow import ShadowRunner
from lma.switches import load_switches


class Answer(NamedTuple):
    result: dict
    served_by: str   # "legacy" or "modern": the code that produced the result


class Router:
    """legacy: old code only. shadow: old code answers, new code is compared in the background.
    modern: new code only. Modules without a modern version always go to legacy."""

    def __init__(self, switches: dict[str, str] | None = None,
                 legacy: dict[str, adapters.Impl] | None = None,
                 modern: dict[str, adapters.Impl] | None = None,
                 shadow: ShadowRunner | None = None) -> None:
        self.fixed_switches = switches
        self.legacy = legacy if legacy is not None else adapters.LEGACY
        self.modern = modern if modern is not None else adapters.MODERN
        self.shadow = shadow if shadow is not None else ShadowRunner()

    def mode(self, module: str) -> str:
        if module not in self.modern:
            return "legacy"
        switches = self.fixed_switches if self.fixed_switches is not None else load_switches()
        return switches.get(module, "legacy")

    def answer(self, module: str, order: dict) -> Answer:
        if module not in self.legacy:
            raise KeyError(f"unknown module '{module}'")
        # Read the switch once. A change during this request applies to the next one.
        mode = self.mode(module)
        if mode == "modern":
            return Answer(self.modern[module](order), "modern")
        result = self.legacy[module](order)
        if mode == "shadow":
            self.shadow.submit(module, self.modern[module], order, result)
        return Answer(result, "legacy")

    def handle(self, module: str, order: dict) -> dict:
        return self.answer(module, order).result
