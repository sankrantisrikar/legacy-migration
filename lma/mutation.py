"""Mutation check: make small mechanical changes to the new code and see which ones are caught.

Nobody chooses these changes by hand. A caught mutant means the comparison would have noticed that
mistake. A mutant that survives is either harmless or shows a gap in the inputs.
"""
from __future__ import annotations

import ast
import copy
from collections.abc import Iterator
from dataclasses import dataclass

from lma import variants
from lma.harness import diff_fields, run_safely
from lma.variants import ModernCode

COMPARISONS = {ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Lt: ast.LtE, ast.LtE: ast.Lt,
               ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In}
ARITHMETIC = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}
LOGIC = {ast.And: ast.Or, ast.Or: ast.And}


@dataclass(frozen=True)
class Mutant:
    file: str
    line: int
    before: str
    after: str
    source: str

    @property
    def name(self) -> str:
        return f"{self.file}.py:{self.line}: {self.before}  ->  {self.after}"


def mutants(files: tuple[str, ...] = variants.FILES) -> Iterator[Mutant]:
    for file in files:
        tree = ast.parse(variants.source(file))
        for index in range(len(_sites(tree))):
            changed = copy.deepcopy(tree)
            node = _sites(changed)[index]
            before = ast.unparse(node)
            _change(node)
            yield Mutant(file, node.lineno, before, ast.unparse(node), ast.unparse(changed))


def _sites(tree: ast.Module) -> list[ast.AST]:
    """Every node that can be changed, leaving out docstrings, type hints and decorators."""
    found: list[ast.AST] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant):
            return
        if _can_change(node):
            found.append(node)
        for name, value in ast.iter_fields(node):
            if name in ("annotation", "returns", "decorator_list"):
                continue
            for child in value if isinstance(value, list) else [value]:
                if isinstance(child, ast.AST):
                    visit(child)

    visit(tree)
    return found


def _can_change(node: ast.AST) -> bool:
    if isinstance(node, ast.Compare):
        return type(node.ops[0]) in COMPARISONS
    if isinstance(node, ast.BinOp | ast.AugAssign):
        return type(node.op) in ARITHMETIC
    if isinstance(node, ast.UnaryOp):
        return isinstance(node.op, ast.Not)
    return isinstance(node, ast.BoolOp) or (
        isinstance(node, ast.Constant) and isinstance(node.value, bool | int | float | str))


def _change(node: ast.AST) -> None:
    if isinstance(node, ast.Compare):
        node.ops[0] = COMPARISONS[type(node.ops[0])]()
    elif isinstance(node, ast.BinOp | ast.AugAssign):
        node.op = ARITHMETIC[type(node.op)]()
    elif isinstance(node, ast.BoolOp):
        node.op = LOGIC[type(node.op)]()
    elif isinstance(node, ast.UnaryOp):
        node.op = ast.UAdd()   # drops the "not": +True is still true
    elif isinstance(node.value, bool):
        node.value = not node.value
    elif isinstance(node.value, int):
        node.value += 1
    elif isinstance(node.value, float):
        node.value = round(node.value + 0.01, 6)
    else:
        node.value += "X"


def catches(records: list[dict], code: ModernCode) -> bool:
    """True as soon as one recorded order gets a different answer."""
    for record in records:
        order, output = record["input"], record["output"]
        rejected = output["status"] == "REJECTED"
        reasons = run_safely(code.validate, order)
        if isinstance(reasons, dict) or bool(reasons) != rejected:
            return True
        if not rejected and any(diff_fields(output[module], run_safely(impl, order))
                                for module, impl in code.impls.items()):
            return True
    return False


def build(mutant: Mutant) -> ModernCode | None:
    """None when the changed file does not even import, which any use would reveal."""
    try:
        return variants.build({mutant.file: mutant.source})
    except Exception:
        return None


def control() -> ModernCode:
    """The unchanged code, sent through the same parse, print and compile steps as every mutant."""
    return variants.build({file: ast.unparse(ast.parse(variants.source(file))) for file in variants.FILES})
