# Receipted-Retrieval Memory Benchmark Protocol v0 (propose-only, OPS22-EXEC)

LongMemEval-V2-style evaluation of governed agentic memory, absorbing arXiv 2605.12493. NO baseline scores are claimed by this artifact; the harness and protocol are the deliverable. Scores, when later run, publish together with per-query receipt verification pass rates, honestly, even if we lose.

## Design
- Memory under test: governed agentic memory = SQL over an immutable event log (szl-lake doctrine). Every event row carries (event_sha256, session_id, ts, kind, payload).
- Query flow: harness issues a query; the memory lane returns answer + the set of source event rows used; the harness mints a governed retrieval receipt binding query_sha256, answer, and the ordered source event_sha256 list; receipt verifies offline.
- Baseline adapters (Mem0, Letta) plug in behind the same interface; their internal retrieval is wrapped so receipts are minted at the adapter boundary for comparability.
- Metric families: (a) task scores on multi-session knowledge, temporal reasoning, knowledge updates, abstention; (b) receipt verification pass rate (ours alone); (c) replayability: re-running the receipt log reproduces identical verdicts.

## Honesty rules
- No score is reported without its receipt log. A failed receipt invalidates the score for that query.
- Abstention cases score abstain-as-correct only when the lane abstains AND no source row supports an answer.
