# Long Dev54 user-assumption addendum

Separate staging run applying the user's explicit assumption to the existing proposed qrels for a shared-pool diagnostic.

- `qrels-dev54-assumed-pool.trec`: 233 positive qrels for 44 of 54 Dev queries.
- `qrels-assumed-confirmed-dev54.csv`: qrel rows with original proposal status plus an assumption-only status.
- `source-evidence-audit.csv`: all source evidence object hashes, quote hashes, locators, and spans checked.
- `record-review-audit.csv`: qrel pair payload/source evidence audit across all 1,030 proposals.
- `pool-metrics-per-query.csv` and `metrics-under-user-assumption.json`: metrics and per-query denominators.
- `qrel-assumption.json`: states the assumption and explicitly says no real human review event is recorded.
- `source/` and `raw/`: exact inputs used to build the qrels and recalculate the stored Hybrid pool metrics.

Reproduce with Python 3.10+ and the supplied ZIP plus SHA sidecar. Use a new empty output directory:

```powershell
python staging/long-evaluation-2374-dev54-002/build_qrel_scenario.py `
  --baseline-zip 'C:/Users/ADMIN/Downloads/baseline-8529-20261215-195848+0700.zip' `
  --sha256-file 'C:/Users/ADMIN/Downloads/baseline-8529-20261215-195848+0700.zip.sha256' `
  --out staging/long-evaluation-2374-dev54-003
```

The assumption is for pool diagnostics only. Original label provenance, 10 missing queries, unjudged Top-10 results, and incomplete full-mode coverage remain explicit.
