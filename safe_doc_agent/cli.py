"""Command-line interface for scan, plan, review, apply, and sandboxed test."""
import argparse
import json
import sys
from .core import SafetyError, scan, coverage, function_map
from .agent import (make_plan, saved_plan, load_plan, validate_plan, unified_diff,
                    write_changes, LLMGenerator)
from .sandbox import run_tests

def parser():
    p = argparse.ArgumentParser(prog="safe-doc", description="Verified documentation proposals for Python repositories.")
    cmds = p.add_subparsers(dest="command", required=True)
    scan_p = cmds.add_parser("scan", help="Inspect repository and show coverage (no writes).")
    scan_p.add_argument("repository")
    scan_p.add_argument("--json", action="store_true")
    plan_p = cmds.add_parser("plan", help="Create verified plan and show a proposed diff; no repository writes.")
    plan_p.add_argument("repository")
    plan_p.add_argument("--output", required=True, help="New JSON plan file, outside the target repository.")
    plan_p.add_argument("--max-steps", type=int, default=500)
    plan_p.add_argument("--retries", type=int, default=2)
    plan_p.add_argument("--llm", action="store_true", help="Opt in to sending limited code excerpts to an external LLM API.")
    plan_p.add_argument("--model")
    for name in ("review", "apply"):
        sub = cmds.add_parser(name, help="Revalidate and show the exact diff" + ("; ask for approval before writing." if name=="apply" else "."))
        sub.add_argument("repository")
        sub.add_argument("--plan", required=True)
    test = cmds.add_parser("test", help="Optionally run repository tests in a restricted local Docker image.")
    test.add_argument("repository")
    test.add_argument("--image", default="python:3.12-slim")
    test.add_argument("--runner", choices=["unittest", "pytest"], default="unittest")
    test.add_argument("--timeout", type=int, default=60)
    return p

def human_summary(plan):
    before, after = plan["coverage_before"], plan["coverage_after"]
    metrics = plan["metrics"]
    print(f"Coverage: {before['documented']}/{before['total']} ({before['percent']}%) -> "
          f"{after['documented']}/{after['total']} ({after['percent']}%) proposed")
    print(f"Steps: {metrics['steps']} | Passed: {metrics['passed']} | Rejected: {metrics['rejected']} "
          f"| LLM calls: {metrics['llm_calls']}")
    print(f"Proposed files: {len(plan['changes'])}")
    for warning in plan["warnings"]:
        print("WARNING:", repr(warning))

def main(argv=None):
    args = parser().parse_args(argv)
    try:
        if args.command == "scan":
            guard, sources, hashes, functions, warnings = scan(args.repository)
            result = {"repository": str(guard.root), "files": sorted(sources), "coverage": coverage(functions),
                      "functions": function_map(functions), "warnings": warnings}
            if args.json:
                print(json.dumps(result, indent=2, ensure_ascii=True))
            else:
                c = result["coverage"]
                print(f"Repository: {guard.root}")
                print(f"Python files and metadata: {len(sources)}")
                print(f"Documentation coverage: {c['documented']}/{c['total']} ({c['percent']}%)")
                for f in functions:
                    print(f"{'DOC ' if f.documented else 'MISS'} {f.id!r}")
                for w in warnings:
                    print("WARNING:", repr(w))
        elif args.command == "plan":
            generator = LLMGenerator(args.model) if args.llm else None
            if generator:
                print("LLM mode: limited source excerpts and evidence will be sent to the configured API.")
            plan = make_plan(args.repository, generator, args.max_steps, args.retries)
            output = saved_plan(args.output, plan)
            human_summary(plan)
            print(unified_diff(plan["changes"]) or "(No changes proposed.)")
            print(f"Plan saved: {output}\nRepository was NOT modified.")
        elif args.command in {"review", "apply"}:
            plan = load_plan(args.plan)
            guard, changes = validate_plan(args.repository, plan)
            print(unified_diff(changes) or "(No changes proposed.)")
            if args.command == "review" or not changes:
                print("Repository was NOT modified.")
                return 0
            if input(f"Apply the displayed verified diff to {len(changes)} file(s)? Type APPLY: ") != "APPLY":
                print("Approval denied; repository was NOT modified.")
                return 0
            # Re-check after reading the user's approval.
            guard, rechecked = validate_plan(args.repository, plan)
            if rechecked != changes:
                raise SafetyError("Diff changed after approval.")
            write_changes(guard, changes)
            print(f"Applied {len(changes)} file(s).")
        elif args.command == "test":
            print("This will execute repository code in a restricted local Docker container.")
            if input("Type RUN to authorize test execution: ") != "RUN":
                print("Cancelled; no tests executed.")
                return 0
            rc, output = run_tests(args.repository, args.image, args.runner, args.timeout)
            print(output)
            print(f"Sandbox exit code: {rc}")
            return rc
        return 0
    except (SafetyError, OSError, ValueError, KeyError, TypeError, SyntaxError, EOFError, KeyboardInterrupt) as exc:
        print(f"ERROR: {str(exc)!r}", file=sys.stderr)
        return 2
