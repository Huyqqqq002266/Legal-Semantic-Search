# Dev54 qrel and metric addendum under the user's assumption

This is a new, separate scenario run bound to the 2,374-record baseline. It applies the user's instruction to treat existing proposed labels as confirmed **for the shared-pool diagnostic only**. It does not alter the sealed baseline, original qrels, reviewer status, or historical run.

## Self-review performed

- Verified all 1,030 proposal pairs against the 2,374-record mapping and record payload SHA-256.
- Rechecked all 2,738 cited source evidence slices across raw and normalized source objects. All raw object hashes, normalized object hashes, quote hashes, and `[start:end]` quote spans matched: 2738/2738, 2738/2738, 2738/2738, 2738/2738.
- The audit is a technical source-bound check. It does not establish whole-file provenance, legal effect, scope/applicability, or exhaustive relevance. Original labels remain `agent_review` / `proposed_agent_source_reference` in the source files and audit ledger.

## Qrel scenario

- Dev54 contains 44 queries with 233 existing proposed positive qrel pairs and 10 queries with no qrels. The 10 unlabeled queries are excluded from the pool metrics, as in the supplied image.
- `qrels-dev54-assumed-pool.trec` contains the 233 existing positive judgments (`qid 0 chunk_id relevance`). `qrels-assumed-confirmed-dev54.csv` preserves original status and adds `scenario_status=assumed_confirmed_for_pool_diagnostic`; it explicitly records `actual_human_confirmation_event=false`.
- No negative judgments were invented. Retrieved IDs absent from the qrel remain unjudged.

## Hybrid pool metrics

| Metric | Macro mean over 44 labeled queries |
|---|---:|
| Recall@5 | 45.3139% |
| Recall@10 | 59.6266% |
| MRR@10 | 0.7338 |
| nDCG@10 (observed gains from the proposed pool) | 0.5976 |

Coverage is 44/54 (81.5%); 10/54 (18.5%) remain out of the formula. First known-positive rank distribution among the 44 is `{"1": 27, "2": 6, "3": 3, "4": 2, "5": 2, "6": 1, "9": 2, "no_hit": 1}`; the median rank when a known positive appears is 1, and the mean among those hits is 2.09. MRR is the mean reciprocal rank, not mean rank.

As the image explains, this is a **shared candidate-pool diagnostic** for tracking retrieval behavior. It is not final acceptance or legal recall. The run does not assert that unjudged Top-10 records are irrelevant. The separate full-run blockers remain: only Hybrid has the stored full Dev54 run; BM25, Dense, and Hybrid+Reranker do not.

## Disputes and provenance

The 36 corrected pair relations in the projection erratum did not change the positive pairs or relevance grades; they are preserved as supplied. `disputes.csv` still flags 19 Dev query IDs without human confirmation, while `IMPORTANT_DISPUTES.md` highlights Q152/Q153 on speed limits and built-up-area applicability. This scenario applies the requested qrel assumption to the existing labels but does not resolve those disputes or interpretation/applicability questions. Original `human_confirmed=0`, `independent=false`, and `blind=false` remain recorded in `metrics-under-user-assumption.json`.

Files `source-evidence-audit.csv`, `record-review-audit.csv`, `pool-metrics-per-query.csv`, and the exact source files under `source/` allow row-level inspection. This addendum does not change the status of the earlier run.
