# Evaluation guide

## Included experiment

`evaluation/results.json` and `evaluation/results.csv` are **actual outputs** from the included offline evaluation script using three **synthetic** repository fixtures with 2, 10 and 25 Python modules. These fixtures are not open-source third-party repositories. The baseline is deterministic; it does not call an LLM. Coverage after means verified **proposed** documentation, not modifications applied to the evaluated repositories.

The controlled ablation injects an invalid parameter or invented installation command into each candidate. With verification disabled, those candidates would be accepted in memory. With verification enabled, they are rejected; an actual agent-loop run separately demonstrates fallback and counts steps. No invalid proposal is applied to disk. This experiment establishes that the verifier catches these controlled violations, not a real-world hallucination frequency.

Human quality rating is intentionally blank: collect independent ratings before making a claim about human quality. Suggested rating criteria (1–5): factual accuracy, clarity, usefulness, completeness and readability. Save ratings in a copy of `human_ratings.csv`.

## Required external repository experiment

For the final coursework evaluation, use local checkouts of three different-size open-source Python repositories, following their licenses. Example candidates: a small teaching/library repository, Click (medium), and Requests or another substantially larger repository; confirm size with the scan rather than assuming these labels. Clone them separately outside the project (internet required), pin each commit, and run:

```sh
python evaluate.py /path/to/small /path/to/medium /path/to/large --output evaluation/external_results.json --max-steps 5000
```

For an opt-in live LLM baseline, make sure you have permission to send source snippets to the provider and understand API charges:

```sh
python evaluate.py /path/to/small /path/to/medium /path/to/large --llm --max-steps 500 --output evaluation/llm_results.json
```

Report coverage before/after-proposed, validator pass rate (passed attempts / all attempts), calls, tokens returned by the API, agent steps and verifier ablation. If the API omits usage, usage_reports will be lower than llm_calls. For a complete end-to-end test, use a disposable copy of each repository, apply reviewed verified changes, re-scan for measured actual coverage, then optionally run its tests within Docker. Collect human ratings and inspect rejected candidates in the plan trace.
