"""Command line: python -m lma <command>. Run with -h for the list."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from lma import adapters, approvals, gate, generator, harness, recorder, search, switches, whatif
from lma.extract.base import MODULE_MAP, write_draft
from lma.extract.llm_extractor import LLMExtractor
from lma.extract.static_extractor import StaticExtractor
from lma.modern import service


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
    routes = switches.load_switches()
    for module in MODULE_MAP:
        info = approvals.get_status(module)
        print(f"{module:10} spec={info['status']:9} reviewer={info['reviewer'] or '-':16} "
              f"route={routes.get(module, 'legacy')}")
    return 0


def cmd_set(a) -> int:
    approvals.set_status(a.module, a.cmd.replace("approve", "approved").replace("reject", "rejected"),
                         a.by, a.note)
    print(f"{a.module}: {approvals.get_status(a.module)['status']} by {a.by}")
    return 0


def print_report(report: harness.Report) -> None:
    print(report.summary())
    for m in report.mismatches[:5]:
        print(json.dumps({k: m[k] for k in ("id", "module", "fields", "legacy", "modern", "input")}))
    if len(report.mismatches) > 5:
        print(f"... {len(report.mismatches) - 5} more mismatches")


def cmd_replay(a) -> int:
    impls, validate = adapters.MODERN, service.validate
    if a.wrong_change:
        code = whatif.build_wrong(a.wrong_change)
        impls, validate = code.impls, code.validate
    report = harness.replay(recorder.load(), impls, validate)
    print_report(report)
    if a.report:
        harness.write_mismatches(report, Path(a.report))
        print(f"full mismatch report: {a.report}")
    print("RESULT: PASS" if report.ok else "RESULT: FAIL")
    return 0 if report.ok else 1


def cmd_migrate(a) -> int:
    decision = gate.cut_over(a.module, a.mode)
    if decision.report:
        print_report(decision.report)
    if not decision.changed:
        print(f"REFUSED: {'; '.join(decision.reasons)}. The switch was not changed.")
        print(f"To record an approval: python -m lma approve {a.module} --by <your name>")
        return 1 if decision.report and not decision.report.ok else 2
    print(f"{a.module}: spec approved by {decision.reviewer}, route set to '{a.mode}'")
    return 0


def cmd_rollback(a) -> int:
    switches.rollback(a.module)   # never gated: rollback must always work
    print(f"{a.module}: route set to 'legacy'")
    return 0


def cmd_console(a) -> int:
    """Uses a temporary state folder, so the panel never touches real approvals or switches."""
    import os
    import socket
    import tempfile
    import threading
    import webbrowser

    import uvicorn

    with tempfile.TemporaryDirectory(prefix="lma-console-") as folder:
        os.environ["LMA_STATE_DIR"] = folder
        from lma.console import app  # builds its session from the folder set above

        listener = socket.create_server(("127.0.0.1", a.port))
        link = f"http://127.0.0.1:{listener.getsockname()[1]}/"
        print(f"Control panel: {link}  (Ctrl+C to stop)", flush=True)
        if not a.no_browser:
            threading.Timer(0.8, webbrowser.open, [link]).start()
        uvicorn.Server(uvicorn.Config(app, log_level="warning")).run(sockets=[listener])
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
    s.add_argument("--wrong-change", choices=whatif.WRONG_RULES)
    s.add_argument("--report", help="write every mismatch to this JSONL file")
    s.set_defaults(fn=cmd_replay)
    s = sub.add_parser("migrate", help="switch a module to new code (needs approved spec)")
    s.add_argument("module", choices=MODULE_MAP)
    s.add_argument("--mode", choices=("shadow", "modern"), default="shadow")
    s.set_defaults(fn=cmd_migrate)
    s = sub.add_parser("rollback", help="send a module back to legacy code")
    s.add_argument("module", choices=MODULE_MAP)
    s.set_defaults(fn=cmd_rollback)
    s = sub.add_parser("console", help="open the migration control panel")
    s.add_argument("--port", type=int, default=0, help="default: any free port")
    s.add_argument("--no-browser", action="store_true")
    s.set_defaults(fn=cmd_console)
    s = sub.add_parser("where", help="search the legacy source and specs")
    s.add_argument("query")
    s.set_defaults(fn=cmd_where)
    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
