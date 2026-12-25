# A Safe and Verifiable Documentation Agent for Python Repositories

Coursework project: a command-line, human-supervised documentation agent.

**Authors:** Hatice Eslem Bayram – 220209007; Meryem Yılmaz – 220209011; İlknur Hançer – 220209020; Beyza Atalay – 220209021.

The application scans Python repositories, detects missing function/method docstrings, proposes a repository README section, validates code-grounded claims, retries rejected candidates, displays a diff and writes only after explicit human approval. It uses an offline generator by default, and has an optional external LLM adapter.

## 1. Run the live demo (no installation or API key required)

Python **3.11 or newer** is required. Open a terminal inside the extracted project folder (the folder containing this README).

```sh
python demo.py
```

On macOS or Linux, use `python3 demo.py` if `python` is not available. On Windows, `py -3 demo.py` also works.

The demo copies the example repository into a temporary directory, scans it, generates a plan, displays the exact diff, and requests approval. Type **APPLY** and press Enter. It then scans the updated temporary repository. The original example files are not changed, so the demo is repeatable. Typing any other answer rejects the changes.

## 2. Run on your own repository

Run these commands from the extracted project folder. Replace the example path with your own repository root. The plan must be saved outside that target repository, and the output filename must not already exist.

```sh
python -m safe_doc_agent scan examples/demo_repo
python -m safe_doc_agent plan examples/demo_repo --output demo-plan.json
python -m safe_doc_agent review examples/demo_repo --plan demo-plan.json
python -m safe_doc_agent apply examples/demo_repo --plan demo-plan.json
python -m safe_doc_agent scan examples/demo_repo
```

Unlike `demo.py`, the `apply` command changes the actual target files if approved. Use a disposable copy or committed Git working tree for experiments. A plan includes source content; keep it private.

Commands:
- `scan`: read-only repository inventory and coverage; `--json` for machine-readable output.
- `plan`: persist the repository map, validation trace, coverage, hashes and verified proposed changes in a JSON file outside the target repo. `--max-steps` limits total attempts; `--retries` limits model attempts per goal before offline fallback.
- `review`: rebuild and revalidate the saved plan and show its diff.
- `apply`: repeat the validation and display the exact diff; only the literal word APPLY authorizes edits.
- `test`: optional, separately approved Docker-isolated test run.

## 3. Optional dependencies and LLM

The offline application and included unit tests use Python's standard library. For the proposal's additional tools (pytest, LibCST, GitPython), optionally create a virtual environment and install:

```sh
python -m pip install -r requirements-dev.txt
```

LibCST checks the concrete-syntax round trip when installed. GitPython supplies commit metadata for Git repositories when installed.

To use the optional LLM adapter, set an API key using environment variables (never commit your key). This is an OpenAI-compatible HTTPS JSON endpoint; default model is configurable. On macOS/Linux:

```sh
export OPENAI_API_KEY="your-key"
export DOC_AGENT_MODEL="your-available-model"
python -m safe_doc_agent plan examples/demo_repo --output llm-plan.json --llm
```

On Windows PowerShell:

```powershell
$env:OPENAI_API_KEY="your-key"
$env:DOC_AGENT_MODEL="your-available-model"
python -m safe_doc_agent plan examples/demo_repo --output llm-plan.json --llm
```

This sends bounded code excerpts and repository evidence to the configured provider. API costs may apply. The LLM chooses strictly evidence-constrained claims; rejected outputs are retried or repaired using offline generation. Optional environment variable `DOC_AGENT_API_URL` configures an approved OpenAI-compatible HTTPS endpoint. Live LLM calls require credentials and provider/network access.

## 4. Testing

Run the application's own tests (not a target repository):

```sh
python -m unittest discover -s tests -v
```

If pytest is installed, the same test suite is compatible with:

```sh
python -m pytest -q
```

Optional sandbox test execution requires Docker and a trusted local image. Pull the image yourself (network required), then choose the separate test command:

```sh
docker pull python:3.12-slim
python -m safe_doc_agent test examples/demo_repo
```

Type RUN to authorize. The actual test command runs with no network, read-only repository/root filesystem, no privileges, limited CPU, memory and process count, and timeout. Default runner is unittest; `--runner pytest --image YOUR_LOCAL_IMAGE` requires pytest already in that image. The application never falls back to running the target's tests directly on the host.

## 5. Evaluation

```sh
python evaluate.py
```

This generates three synthetic repositories of different sizes, evaluates documentation coverage and performs a controlled verifier ablation. See the included JSON and CSV results and `docs/EVALUATION.md` to evaluate real open-source repositories and collect human quality ratings.

## 6. Files

| File/folder | Purpose |
|---|---|
| safe_doc_agent/core.py | Path guard, AST mapping, evidence and validators |
| safe_doc_agent/agent.py | Planner/executor, retries, persistent plan and approval-safe change application |
| safe_doc_agent/cli.py | Command line |
| safe_doc_agent/sandbox.py | Optional Docker test execution |
| demo.py | Repeatable interactive demo |
| examples/demo_repo/ | Example target Python repository |
| tests/test_agent.py | Automated application tests |
| evaluate.py | Reproducible metrics and verifier ablation |
| evaluation/ | Measured synthetic experiment results and blank human-rating template |
| docs/AGENT_DESIGN.md | Agent block diagram, PEAS, safety and failure analysis |
| docs/EVALUATION.md | Evaluation methodology and instructions for external evaluation |

## 7. Scope and limitations

This is a functional, conservative prototype. It validates syntactically observable facts, not all program semantics: it will not invent detailed parameter intent or infer a runtime guarantee. Existing documentation is preserved, and unsupported inline functions, unreadable/oversized files and non-UTF-8 sources are skipped with warnings. The system does not verify that existing human-written docs are current. The security guard is not hardened against a hostile concurrent local process; use a disposable repository copy and trusted environment. Docker execution, live LLM calls, the optional libraries, third-party repository evaluations and human ratings require the corresponding local setup and were not verified in the included offline experiment.
