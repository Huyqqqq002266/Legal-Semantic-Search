# Long evaluation: locked 2,374-record baseline, Dev54

Run `long-evaluation-2374-dev54-001`. This is an audit and re-score of stored baseline evidence, not a new four-mode benchmark.

## Binding and integrity

- Dataset: `vtls-project2-structured.v9-candidate.1`, snapshot `2025-01-01`, 2,374 target records.
- Dev set: 54 query IDs from `evaluation/dev54/dev-queries.csv`; stored Hybrid request text and order match the CSV.
- Baseline ZIP SHA-256: `c144c924cc90a2dbb4b38daa494bf6f278db4e33d3d89120984804300b98318d`; the supplied sidecar matches. The nested retrieval ZIP also matches the hash in `BASELINE.json` and both ZIP CRC scans pass.
- Final BM25 mapping: 2,374 unique record IDs. All 1,030 proposal qrel pairs bind to a current record and payload hash; no missing IDs or payload mismatches. This validates the technical binding only, not legal applicability or relevance acceptance.

## Existing run coverage

| Mode | Warmup | Smoke | Full Dev54 | Status |
|---|---:|---:|---:|---|
| bm25 | 1 | 4 | 0 | smoke only |
| dense | 1 | 4 | 0 | smoke only |
| hybrid | 1 | 18 | 54 | stored full run |
| hybrid_rerank | 1 | 4 | 0 | smoke only |

Only the stored Hybrid run has all 54 Dev queries. It is Top-10; guided, penalty preference, condition preference, and evidence-rerank flags are off. Requested and executed modes match in all stored rows. The four-mode target is therefore **incomplete**. Hybrid component ranks embedded in its response are not a substitute for standalone BM25 or Dense runs.

## Hybrid latency and answer status

The 54 stored Hybrid Dev requests all returned HTTP 200, with zero recorded errors and zero timeouts. Warmup and smoke rows are excluded.

| Measure | p50 (median) | p95 (nearest-rank) | Max |
|---|---:|---:|---:|
| HTTP ms | 428.45 | 1034.77 | 2542.69 |
| Server ms | 416.00 | 1027.93 | 2535.31 |
| Search ms | 299.28 | 411.90 | 448.00 |
| Encode ms | 274.40 | 387.52 | 423.72 |

Percentile method: p50 is the median; p95 is nearest-rank, sorted at `ceil(0.95*n)-1`. These are measurements from the supplied log, not a replay on this workspace.

Answer-card states, separate from retrieval metrics: `{"clarify": 4, "full": 31, "partial": 7, "related": 12}`. The baseline report separately states 30/54 passed its agent-proposed full-component check; do not equate that with `answer_status=full` or with legal correctness.

## Agent-proposed reference-pool diagnostic

The Dev54 subset has 44 queries with agent-proposed qrels (233 positive reference pairs) and 10 queries without qrels. The reference qrels contain no explicit relevance-0 judgments. Across the seven sources, proposed-qrel coverage is: SRC-001 12/12, SRC-002 15/15, SRC-003 3/3, SRC-004 2/3, SRC-005 3/3, SRC-006 3/9, SRC-007 6/9. The 18 targets added in the locked baseline have no qrel proposals; they occur 32 times in the stored Hybrid Dev54 Top-10 lists and remain unjudged.

| Diagnostic over the 44 proposal-bearing queries | Macro mean |
|---|---:|
| Pool Recall@5 | 0.4531 |
| Pool Recall@10 | 0.5963 |
| Pool MRR@10 | 0.7338 |
| Observed-gain pool nDCG@10 | 0.5976 |

These numbers describe overlap with the **incomplete proposed positive-reference pool only**. Query-level denominators and hits are in `hybrid-dev54-per-query.csv`. Results absent from qrels remain unjudged; they are not declared legally irrelevant. The observed-gain nDCG sums only proposed-qrel gains at their actual ranks and uses only proposed positives for IDCG. These are not accepted-label metrics, not corpus-wide legal recall, and not official Project 2 scores.

## Official metrics and comparison

Official Recall@5/10, MRR@10, and nDCG@10 remain `null` with status `PENDING_LABELS`: the source-review manifest records `human_confirmed=0`, `independent=false`, and `blind=false`. Existing qrels are agent proposals with incomplete positive/reference coverage. Ten Dev queries have no proposed qrels. No qrel was promoted to accepted.

Hybrid-minus-BM25 is **not measurable** from this baseline: BM25 has 0 full Dev54 runs, versus 54 Hybrid runs. Dense and Hybrid+Reranker are likewise missing full Dev54 runs. No quality conclusion about Hybrid vs BM25 is supported.

## Example rows from the stored Hybrid log

`hybrid-dev54-per-query.csv` contains all 54 original query texts, Top-10 IDs, citations, matching proposal ranks, response status, and timing. A matched proposal is only a positive reference in the agent pool; it does not prove a legally correct answer. Queries with no proposed hit must not be described as retrieval failures without complete judgments.

| Query | Observed proposal-pool result |
|---|---|
| Q001, “Mức phạt tiền và trừ điểm giấy phép lái xe đối với người điều khiển xe ô tô không chấp hành hiệu lệnh của đèn tín hiệu giao thông là bao nhiêu?” | 2 proposed positive hits at ranks 1 and 7 (direct grade 2 and dependency grade 1). This is a pool match only. |
| Q003, “Tôi lái xe ô tô 5 chỗ đi qua ngã tư khi đèn tín hiệu đã chuyển sang màu đỏ và bị camera ghi lại thì bị xử phạt hành chính và trừ điểm GPLX như thế nào?” | 6 proposed positive references, none in the stored Top-10, although `answer_status=full`. The proposal pool is partial, so this is neither a confirmed miss nor proof the answer is correct. |

## Long handoff status

| Deliverable | State |
|---|---|
| Locked corpus/index/config binding | Verified against the supplied archive and mapping |
| Raw full Dev54 run | Hybrid only, preserved from baseline |
| Four-mode full Dev54 comparison | Blocked: three full runs absent |
| At least 12 source-reviewed Dev queries across seven sources | Not accepted/established by this pack; existing material remains agent-proposed |
| Proposed-pool diagnostic metrics | Calculated for 44 proposal-bearing Hybrid queries; explicitly non-official |
| Accepted-label metrics and Hybrid–BM25 conclusion | Pending human source review and full same-condition BM25 run |

See `REVIEW-NOTES.md`, `BLOCKERS.md`, `PROJECT2-CHECKLIST.md`, `mode-coverage.csv`, `qrels-proposed-audit.csv`, and `metrics.json`. No application, index, qrels acceptance, or model was changed or run.
