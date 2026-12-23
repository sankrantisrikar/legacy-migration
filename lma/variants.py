"""Builds a changed copy of the modern code in memory. Files on disk are never touched.

Used for the deliberate wrong rules and for the mutation check.
"""
from __future__ import annotations

import importlib
import itertools
import sys
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from types import ModuleType

from lma.adapters import Impl
from lma.harness import Validator
from lma.modern import models

MODERN_DIR = Path(__file__).resolve().parent / "modern"
# In import order: each file may import the ones before it.
FILES = ("money", "pricing", "shipping", "validation", "service")
_numbers = itertools.count(1)


@dataclass(frozen=True)
class ModernCode:
    impls: dict[str, Impl]
    validate: Validator


@cache
def source(name: str) -> str:
    return (MODERN_DIR / f"{name}.py").read_text()


def build(changed: dict[str, str] | None = None) -> ModernCode:
    """Compile the modern files, taking the source from `changed` where given."""
    changed = changed or {}
    unknown = set(changed) - set(FILES)
    if unknown:
        raise ValueError(f"unknown modern files: {sorted(unknown)}")
    package = f"lma_variant_{next(_numbers)}"
    names = [package, f"{package}.models", *(f"{package}.{name}" for name in FILES)]
    root = ModuleType(package)
    root.__path__ = []   # marks it as a package, so relative imports resolve to this copy
    sys.modules[package] = root
    sys.modules[f"{package}.models"] = models
    try:
        for name in FILES:
            module = ModuleType(f"{package}.{name}")
            module.__package__ = package
            sys.modules[module.__name__] = module
            exec(compile(changed.get(name, source(name)), f"<{name}.py>", "exec"), module.__dict__)
        built = importlib.import_module(f"{package}.service")
    finally:
        for name in names:
            sys.modules.pop(name, None)
    return ModernCode({"pricing": built.price, "shipping": built.ship}, built.validate)
