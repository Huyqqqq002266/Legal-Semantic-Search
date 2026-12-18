# Project 2 handoff checklist, evidence and status

This checklist maps the eight conditions in the assignment DOCX to artifacts in this pack and the supplied locked baseline. Status describes only evidence actually present; it is not system acceptance.

| # | Requirement | Evidence available | Status |
|---:|---|---|---|
| 1 | Data: seven-source inventory, source/structure proof, corpus–BM25–Dense mapping and checksums | `source/BASELINE.json`, `source/bm25-index-manifest.json`, `source/document_mapping.jsonl`, `baseline-binding.json`. This pack verifies 2,374 mapping IDs and exact qrel payload binding; it does not re-audit every raw region or independently validate Dense vectors. | Partial; package binding verified |
| 2 | Four modes execute as requested with no hidden fallback | `mode-coverage.csv`; existing log has 54 Hybrid Dev rows, but BM25, Dense, Hybrid+Reranker have smoke only. | Incomplete |
| 3 | Multi-part answers preserve evidence, conditions and missing parts; known critical errors closed | `hybrid-dev54-per-query.csv` separates answer status from retrieval metrics. This pack does not manually accept answer correctness or establish closure of the known DAT/out-of-scope cases. | Not established |
| 4 | Openable sources, locators, parents and table evidence | Proposal quotes/locators are preserved in `source/qrels-agent-reference.json`; binding hashes are checked. No fresh source readback or human legal review was performed here. | Partial; technical references preserved |
| 5 | Compare four modes on the same questions and show latency/error behavior | `mode-coverage.csv`, `metrics.json`, and `raw/hybrid-dev54-live-runs.jsonl` cover Hybrid Dev54 only; other modes lack full runs. | Incomplete |
| 6 | Reviewed qrels, Recall@5/10, MRR, nDCG, latency, and Hybrid–BM25 conclusion | `qrels-proposed-audit.csv`, `REVIEW-NOTES.md`, `metrics.json`, `EVALUATION.md`. Proposed-pool diagnostic only; 0 human-confirmed qrels. Hybrid–BM25 delta is null. | Incomplete; official metrics pending |
| 7 | Operations: launcher/readiness, TC-11 recovery, presentation-machine package | Baseline handoff report is preserved in `source/baseline-report.md`; this Long analysis did not run the application, browser, or TC-11. | Not evaluated in this pack |
| 8 | Release package, config, checksums, evaluation report, limitations and rollback | Baseline archive hash and this pack's `manifest.json`/`SHA256SUMS.txt` are recorded. This pack does not create or approve a release ZIP. | Partial; evaluation pack only |

## Evaluation gate

Long's work cannot be marked accepted from this evidence. Required next evidence: human source review for the selected sample, three full same-condition Dev54 runs (BM25, Dense, Hybrid+Reranker), then official per-query and aggregate metrics bound to these same query and index hashes. Keep all unresolved labels pending and report the current 44-query pool diagnostic separately.
