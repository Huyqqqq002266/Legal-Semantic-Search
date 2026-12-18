# Review notes and qrel status

## Current state

- The source-review bundle contains 1,030 qrel proposals over 157 query IDs. Every row is `origin=agent_review` and `review_status=proposed_agent_source_reference`; no `reviewer_ref` is set.
- The source-review manifest records `human_confirmed=0`, `independent=false`, and `blind=false`.
- Relevance grades in the proposal pool: `{"1": 504, "2": 526}`. Relations: `{"dependency_only": 540, "direct": 490}`. Completeness: `{"partial_component": 1030}`. There are 0 explicit relevance-0 judgments; absence from the file is unjudged, not a negative.
- The Dev54 subset has 44 query IDs with proposals and 10 with none. Proposed qrels bind by exact record ID and payload SHA-256 to the 2,374-record final mapping (1,030/1,030 pairs match). This proves binding, not independent legal review.
- All 18 targets added in the locked baseline have 0 proposal qrels. Those targets must not inherit labels from old content or be treated as irrelevant by default.

## Coverage by source in Dev54

| Source | Proposal-bearing queries | Dev queries |
|---|---:|---:|
| SRC-001 | 12 | 12 |
| SRC-002 | 15 | 15 |
| SRC-003 | 3 | 3 |
| SRC-004 | 2 | 3 |
| SRC-005 | 3 | 3 |
| SRC-006 | 3 | 9 |
| SRC-007 | 6 | 9 |


## Evidence and disputes

The exact proposal file, source locators/quotes, manifest, disputes, and projection erratum are preserved under `source/`. `qrels-proposed-audit.csv` adds only the result of a mechanical final-index payload binding check; it does not edit the proposal, settle disputes, or create a reviewer event. Source quotes and hashes do not establish full-file provenance, legal effect, applicability, or exhaustive qrel completeness.

No new human-reviewed label is claimed in this run. Accordingly, there is no `qrels-reviewed.csv` and no accepted status fabricated here. The proposed-pool diagnostics in `metrics.json` are kept separate from official metrics.
