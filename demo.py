"""Copy the sample into a temporary directory and demo scan/plan/apply interactively."""
from pathlib import Path
import tempfile
import shutil
from safe_doc_agent.cli import main

def run():
    with tempfile.TemporaryDirectory(prefix="safe-doc-demo-") as dir:
        temp = Path(dir)
        repo = temp / "calculator-demo"
        shutil.copytree(Path(__file__).parent / "examples" / "demo_repo", repo)
        plan = temp / "plan.json"
        print("\n=== 1. Scan original repository ===")
        if main(["scan", str(repo)]): return 1
        print("\n=== 2. Generate and verify a draft ===")
        if main(["plan", str(repo), "--output", str(plan)]): return 1
        print("\n=== 3. Human approval (temporary demo copy) ===")
        if main(["apply", str(repo), "--plan", str(plan)]): return 1
        print("\n=== 4. Scan after decision ===")
        return main(["scan", str(repo)])

if __name__ == "__main__":
    raise SystemExit(run())
