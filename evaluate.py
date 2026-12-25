"""Reproducible read-only evaluation and controlled verifier ablation."""
import argparse
import copy
import csv
import json
from pathlib import Path
import tempfile

from safe_doc_agent.agent import make_plan, LLMGenerator
from safe_doc_agent.core import (scan, function_candidate, readme_candidate,
                                 verify_function, verify_readme)

class FaultGenerator:
    """Controlled hallucination: deliberately wrong metadata, not a real LLM."""
    name = "fault-injection"
    def __init__(self):
        self.injected = 0
    def suggest(self, kind, evidence, previous_errors, metrics):
        bad = copy.deepcopy(evidence["expected"])
        self.injected += 1
        if kind == "readme":
            bad["setup_commands"].append("pip install fabricated-dependency")
        else:
            bad["parameters"].append("fabricated_parameter")
        return bad

def fixtures(base):
    """Generate three explicitly synthetic repository fixtures."""
    repos = []
    for label, files, per_file in [("small", 2, 5), ("medium", 10, 12), ("large", 25, 20)]:
        root = base / label
        root.mkdir(exist_ok=True)
        for i in range(files):
            lines = ['"""Synthetic evaluation module."""', ""]
            for j in range(per_file):
                lines += [f"def function_{i}_{j}(value, amount=1):"]
                if j % 5 == 0:
                    lines += ['    """Return the sum of the supplied arguments."""']
                lines += ["    return value + amount", ""]
            (root / f"module_{i:02d}.py").write_text("\n".join(lines), encoding="utf-8")
        (root / "requirements.txt").write_text("# Standard library only\n", encoding="utf-8")
        repos.append((label, root))
    return repos

def evaluate(label, root, llm, max_steps):
    generator = LLMGenerator() if llm else None
    plan = make_plan(root, generator=generator, max_steps=max_steps)
    _, sources, _, functions, _ = scan(root)
    # A/B: identical invalid suggestions supplied to two decision policies.
    # The verifier-off branch accepts in memory only, never creates files/diffs.
    injected = [("README.md", verify_readme, readme_candidate(sources, functions), "readme")]
    for f in functions:
        if not f.documented and f.supported:
            injected.append((f.id, (lambda expected, c, f=f: verify_function(f, c)), function_candidate(f), "docstring"))
    invalid = len(injected)
    rejected = 0
    accepted_with = 0
    for goal, verify, expected, kind in injected:
        candidate = copy.deepcopy(expected)
        if kind == "readme":
            candidate["setup_commands"].append("pip install fabricated-dependency")
        else:
            candidate["parameters"].append("fabricated_parameter")
        if verify(expected, candidate):
            rejected += 1
        else:
            accepted_with += 1
    # Run actual planner recovery with the same fault type, with max_steps limiting work.
    recovery = make_plan(root, FaultGenerator(), max_steps=max_steps, retries=1)
    metrics = plan["metrics"]
    return {
        "repository": label, "python_files": sum(p.endswith(".py") for p in sources),
        "coverage_before": plan["coverage_before"], "coverage_after_proposed": plan["coverage_after"],
        "validator_pass_rate_percent": metrics["validator_pass_rate"],
        "steps": metrics["steps"], "llm_calls": metrics["llm_calls"],
        "input_tokens": metrics["input_tokens"], "output_tokens": metrics["output_tokens"],
        "usage_reports": metrics["usage_reports"], "human_quality_rating_1_to_5": None,
        "proposed_files": len(plan["changes"]), "warnings": plan["warnings"],
        "ablation": {"controlled_suggestions": len(injected),
                     "invalid_suggestions": invalid,
                     "invalid_accepted_without_verifier": invalid,
                     "invalid_accepted_with_verifier": accepted_with,
                     "invalid_rejected_with_verifier": rejected,
                     "actual_recovery_rejections": recovery["metrics"]["rejected"],
                     "actual_recovery_verified": recovery["metrics"]["passed"],
                     "actual_recovery_steps": recovery["metrics"]["steps"],
                     "recovery_coverage_proposed_percent": recovery["coverage_after"]["percent"]}
    }

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("repositories", nargs="*", type=Path, help="Three or more local Python repository roots; defaults to three synthetic fixtures.")
    p.add_argument("--output", type=Path, default=Path("evaluation/results.json"))
    p.add_argument("--llm", action="store_true", help="Opt in to external API for baseline only; potentially many calls.")
    p.add_argument("--max-steps", type=int, default=2000)
    args = p.parse_args()
    with tempfile.TemporaryDirectory(prefix="doc-agent-evaluation-") as temp:
        repos = ([(p.name, p.resolve()) for p in args.repositories] if args.repositories
                 else fixtures(Path(temp)))
        output = args.output.resolve()
        for _, root in repos:
            if output == root or root in output.parents:
                p.error("Evaluation output must be outside every evaluated repository.")
        results = [evaluate(label, root, args.llm, args.max_steps) for label, root in repos]
        payload = {"dataset_type": "user-supplied local repositories" if args.repositories else "synthetic fixtures",
                   "generator": "llm" if args.llm else "offline", "coverage_after_meaning": "verified proposal, not applied",
                   "ablation_meaning": "controlled fault injection; not an empirical LLM hallucination rate",
                   "human_rating_status": "not collected; rating is intentionally null", "repositories": results}
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        csv_path = output.with_suffix(".csv")
        with csv_path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["repository", "files", "functions", "before_percent", "after_proposed_percent",
                             "validator_pass_percent", "steps", "llm_calls", "input_tokens", "output_tokens",
                             "human_rating_1_to_5", "invalid_accepted_verifier_off", "invalid_accepted_verifier_on"])
            for r in results:
                writer.writerow([r["repository"], r["python_files"], r["coverage_before"]["total"],
                                 r["coverage_before"]["percent"], r["coverage_after_proposed"]["percent"],
                                 r["validator_pass_rate_percent"], r["steps"], r["llm_calls"],
                                 r["input_tokens"], r["output_tokens"], "",
                                 r["ablation"]["invalid_accepted_without_verifier"],
                                 r["ablation"]["invalid_accepted_with_verifier"]])
        print(json.dumps(payload, indent=2))
        print(f"\nResults: {output} and {csv_path}")

if __name__ == "__main__":
    main()
