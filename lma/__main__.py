"""Command line: python -m lma <command>. Run with -h for the list."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lma import adapters, approvals, generator, harness, recorder, router, search, whatif
from lma.extract.base import MODULE_MAP, write_draft
from lma.extract.llm_extractor import LLMExtractor
from lma.extract.static_extractor import StaticExtractor


def cmd_record(a) -> int:
    n = recorder.record(generator.generate_orders(a.seed, a.count))
    print(f"recorded {n} transactions to {recorder.GOLDEN_PATH}")
    return 0


def cmd_extract(a) -> int:
    extractor = LLMExtractor() if a.llm else StaticExtractor()
    path = write_draft(a.module, extractor.extract(a.module), "llm-draft" if a.llm else "draft")
    print(f"wrote {path}. Review it, then write or update specs/{a.module}.md")
    return 0


def cmd_status(a) -> int:
    switches = router.load_switches()
    for module in MODULE_MAP:
        info = approvals.get_status(module)
        print(f"{module:10} spec={info['status']:9} reviewer={info['reviewer'] or '-':16} "
              f"route={switches.get(module, 'legacy')}")
    return 0


def cmd_set(a) -> int:
    approvals.set_status(a.module, a.cmd.replace("approve", "approved").replace("reject", "rejected"),
                         a.by, a.note)
    print(f"{a.module}: {approvals.get_status(a.module)['status']} by {a.by}")
    return 0


def run_replay(impls, report_path: Path | None = None) -> harness.Report:
    report = harness.replay(recorder.load(), impls)
    print(report.summary())
    for m in report.mismatches[:5]:
        print(json.dumps({k: m[k] for k in ("id", "module", "fields", "legacy", "modern", "input")}))
    if len(report.mismatches) > 5:
        print(f"... {len(report.mismatches) - 5} more mismatches")
    if report_path:
        harness.write_mismatches(report, report_path)
        print(f"full mismatch report: {report_path}")
    return report


def cmd_replay(a) -> int:
    impls = whatif.impls_with(a.wrong_change) if a.wrong_change else adapters.MODERN
    report = run_replay(impls, Path(a.report) if a.report else None)
    print("RESULT: PASS" if report.ok else "RESULT: FAIL")
    return 0 if report.ok else 1


def cmd_migrate(a) -> int:
    try:
        info = approvals.require_approved(a.module)
    except approvals.NotApproved as exc:
        print(f"REFUSED: {exc}")
        return 2
    if a.module not in adapters.MODERN:
        print(f"REFUSED: no modern implementation registered for '{a.module}'")
        return 2
    report = run_replay({a.module: adapters.MODERN[a.module]})
    if not report.ok:
        print("REFUSED: golden master mismatches. The switch was not changed.")
        return 1
    router.set_switch(a.module, a.mode)
    print(f"{a.module}: spec approved by {info['reviewer']}, route set to '{a.mode}'")
    return 0


def cmd_rollback(a) -> int:
    router.set_switch(a.module, "legacy")   # never gated: rollback must always work
    print(f"{a.module}: route set to 'legacy'")
    return 0


def cmd_where(a) -> int:
    for hit in search.search(a.query):
        print(f"{hit['score']:6}  {hit['where']}  |  {hit['preview']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="lma")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("record", help="generate orders and record the golden master")
    s.add_argument("--seed", type=int, default=42)
    s.add_argument("--count", type=int, default=600)
    s.set_defaults(fn=cmd_record)
    s = sub.add_parser("extract", help="write a draft spec for one module")
    s.add_argument("module", choices=MODULE_MAP)
    s.add_argument("--llm", action="store_true", help="use the untested LLM adapter")
    s.set_defaults(fn=cmd_extract)
    sub.add_parser("status", help="spec status and route per module").set_defaults(fn=cmd_status)
    for name in ("approve", "reject"):
        s = sub.add_parser(name, help=f"{name} the reviewed spec of a module")
        s.add_argument("module", choices=MODULE_MAP)
        s.add_argument("--by", required=True, help="reviewer name, stored with the decision")
        s.add_argument("--note", default="")
        s.set_defaults(fn=cmd_set)
    s = sub.add_parser("replay", help="golden-master replay, exit 1 on any mismatch")
    s.add_argument("--wrong-change", choices=whatif.WRONG_CHANGES)
    s.add_argument("--report", help="write every mismatch to this JSONL file")
    s.set_defaults(fn=cmd_replay)
    s = sub.add_parser("migrate", help="switch a module to new code (needs approved spec)")
    s.add_argument("module", choices=MODULE_MAP)
    s.add_argument("--mode", choices=("shadow", "modern"), default="shadow")
    s.set_defaults(fn=cmd_migrate)
    s = sub.add_parser("rollback", help="send a module back to legacy code")
    s.add_argument("module", choices=MODULE_MAP)
    s.set_defaults(fn=cmd_rollback)
    s = sub.add_parser("where", help="search the legacy source and specs")
    s.add_argument("query")
    s.set_defaults(fn=cmd_where)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
