# Long evaluation pack: Dev54 / 2,374 records

This run audits the user-confirmed locked target `vtls-project2-structured.v9-candidate.1` (2,374 records, snapshot `2025-01-01`). It uses Python standard library only and reads the supplied baseline ZIP without changing it.

## Contents

- `EVALUATION.md`: findings, available metrics, and completion status.
- `PROJECT2-CHECKLIST.md`: requirement-to-evidence status for the eight handoff conditions.
- `metrics.json`, `hybrid-dev54-per-query.csv`, `mode-coverage.csv`: machine-readable outputs.
- `raw/hybrid-dev54-live-runs.jsonl`: the exact stored Hybrid Dev54 rows selected from the baseline log.
- `source/`: the exact Dev query CSV, proposed qrels, review manifest/disputes, baseline binding, index mapping/manifest, and original baseline report needed to inspect/recalculate this analysis.
- `qrels-proposed-audit.csv`: proposal labels plus mechanical current-index payload binding results; labels/status were not altered.
- `analyze_long.py`: stdlib analysis and output generator.
- `baseline-binding.json`: ZIP, query, qrel, mapping, and run binding checks.

## Replay

Use Python 3.10+ and the same baseline ZIP plus sidecar. Choose a **new empty** output directory because the script refuses to overwrite a prior run:

```powershell
python staging/long-evaluation-2374-dev54-001/analyze_long.py `
  --baseline-zip 'C:/Users/ADMIN/Downloads/baseline-8529-20261215-195848+0700.zip' `
  --sha256-file 'C:/Users/ADMIN/Downloads/baseline-8529-20261215-195848+0700.zip.sha256' `
  --out staging/long-evaluation-2374-dev54-002
```

The script only audits and scores the stored Hybrid log against the proposed positive-reference pool. It does not invoke any retrieval mode or model. Official metrics remain null until human qrels and full comparable runs exist.
