# Agent design

## PEAS
| Component | Definition |
|---|---|
| Performance | Documentation coverage, verified proposal rate, accuracy of code claims, bounded steps, absence of unauthorized writes |
| Environment | User-selected local Python repository, optional model endpoint, optional Docker container |
| Actuators | Generate candidate JSON, validate, propose unified diff, write after approval, optionally invoke isolated tests |
| Sensors | AST signatures, explicit returns/yields/raises, dependency metadata, file hashes, validation errors, human approval |

The system is a **goal-based, model-based agent**. A repository map describes its environment. The planner chooses a README goal and undocumented function goals. The executor uses a deterministic generator or optional LLM, validates the candidate, and records the observation. Invalid output returns feedback to the generator up to the retry/step limits; a deterministic fallback is available.

## System block diagram

```mermaid
flowchart TD
  A[User: target repository] --> B[Path guard and AST scanner]
  B --> M[(Repository map and hashes)]
  M --> P[Planner: README and missing docstrings]
  P --> G[Offline generator or optional LLM]
  G --> V[Evidence validator]
  V -->|Rejected; budget remains| G
  V -->|Verified| C[AST-preserving edit builder]
  V -->|Budget exhausted| S[Skip and record warning]
  C --> D[Plan JSON and unified diff]
  D --> H{Human approval}
  H -->|No| N[No repository writes]
  H -->|Yes| R[Re-scan and revalidate snapshot]
  R -->|Changed or tampered| N
  R -->|Matches| W[Apply verified edits]
  W --> T[Optional separately approved Docker tests]
```

The agent operates in the Goal → Decide → Act → Observe loop. The repository map, processed IDs, original snapshot hashes, proposed before/after text, validation trace, coverage and token metrics are persisted in the plan JSON. Plans can be reviewed and applied in a later process. If the repository changes, a new plan must be generated.

## Verification
- Signatures are extracted with AST, including positional-only, keyword-only, varargs, kwargs, methods and async functions.
- The generator chooses from supported summary statements and must reproduce the exact parameter list, explicit return/yield classification and named explicit raises. This is conservative syntactic verification, not a theorem about runtime behavior.
- README inventories and setup commands are generated from parseable Python filenames and supported dependency metadata. Existing human-authored README text is retained outside the generated marker block.
- Every inserted docstring is parsed back and compared with the approved candidate. The executable AST must be identical after removing only the newly inserted docstrings. If installed, LibCST additionally checks a concrete syntax round trip.
- The selected repository is never imported during analysis. GitPython optionally reads repository commit metadata.

## Safety model
- Restrict source access to regular files inside the chosen root; reject symlinks, hard links, traversal, oversized files and invalid UTF-8. Exclude common environment/generated directories.
- A plan is stored outside the target repo. No modifications until the user reviews the exact unified diff and types APPLY.
- Validate plan candidates, regenerated diff and content hashes before and after approval. Stage writes atomically per file, with best-effort rollback. Do not use a repository actively being edited by another process; this is not a hostile-concurrency guarantee.
- Docker tests use an explicit RUN confirmation, no network, non-root user, no Linux capabilities, no-new-privileges, read-only root/repository, fixed resource limits, a temporary filesystem and a timeout. Only a trusted, already-local image is accepted (no automatic pulling). Docker is isolation, not an absolute security boundary. Use a disposable VM for truly hostile repositories.
- Optional LLM mode transmits bounded selected function excerpts and structural metadata to the configured HTTPS endpoint. Do not use it with confidential repositories without authorization. The model cannot invoke any tools or run arbitrary instructions. Validation prevents unsupported JSON claims, not all possible prompt-injection side effects at the provider.

## Failure-case analysis

| Failure | Response | Remaining limitation |
|---|---|---|
| Invented parameter, return, raise or dependency | Reject and feed validation errors back; bounded fallback | Semantic correctness beyond visible syntactic facts is not proven |
| Infinite retries | Maximum steps and bounded per-goal retries | Agents may leave undocumented functions when budget expires |
| Context overflow | Limit code excerpt and serialized prompt; fallback | Very large repositories may exceed scan limits |
| Path traversal / symbolic or hard link | Reject guarded path | Not designed for adversarial concurrent filesystem changes |
| Malicious import / test | AST scan does not import code; Docker only for approved test execution | Docker daemon/image must be trusted; no guaranteed containment |
| Tampered or stale plan | Recompute the proposal and compare hashes | New independent files unrelated to the scan are outside the snapshot |
| Existing stale docs | Preserve rather than overwrite | A separate review is needed to identify semantic drift in existing documentation |
| Inline suites / unsupported encodings | Skip and warn | Coverage may remain below 100% |
