"""LLM extractor. UNTESTED: no API key was available when this project was built.

Turns the legacy code plus the static facts into plain-English business rules.
Needs ANTHROPIC_API_KEY. MODEL defaults to "claude-haiku-5-5".
The output is a draft. It goes through the same human approval step.
"""
from __future__ import annotations

import json
import os

from .base import LEGACY_SOURCE
from .static_extractor import collect_facts

PROMPT = """You are documenting a legacy order-management module called "{module}".
Below are facts from static analysis, then the source code.
Write numbered plain-English business rules in Markdown. For each rule give the
function and line it comes from. List anything that looks like an accident
(boundary, rounding step, special case) under "Possible quirks". Do not invent
rules that the code does not implement.

STATIC FACTS:
{facts}

SOURCE:
{source}
"""


class LLMExtractor:
    name = "llm"

    def __init__(self, model: str | None = None) -> None:
        self.model = model or os.environ.get("MODEL", "claude-haiku-5-5")

    def extract(self, module: str) -> str:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            raise RuntimeError("ANTHROPIC_API_KEY is not set. Use the static extractor.")
        import anthropic  # imported here so the offline path needs no SDK

        facts = collect_facts(module)
        lines = LEGACY_SOURCE.read_text().splitlines()
        source = "\n".join(
            f"{i}: {lines[i - 1]}" for f in facts["functions"]
            for i in range(f["line"], f["end_line"] + 1))
        client = anthropic.Anthropic()
        message = client.messages.create(
            model=self.model, max_tokens=2000,
            messages=[{"role": "user", "content": PROMPT.format(
                module=module, facts=json.dumps(facts, indent=1), source=source)}])
        text = "".join(block.text for block in message.content if block.type == "text")
        return f"# Draft spec: {module} (LLM, model {self.model}, needs human review)\n\n{text}\n"
