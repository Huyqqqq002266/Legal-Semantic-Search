"""Offline consistency check. No imports from the serving application."""
import argparse
import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
E = ROOT / "evaluation/v105"
sys.path.insert(0, str(E))


def load(path):
    return json.loads(path.read_bytes())


def check(condition, message):
    if not condition:
        raise ValueError(message)


def replay(log):
    subprocess.run([sys.executable, "-X", "utf8", "-B", str(E/"verify.py")], check=True)
    from score_dev54 import score, save, queries, judged, groups

    manifest = load(E/"display/eval_manifest.json")
    for path, meta in manifest["files"].items():
        raw = (E/"display"/path).read_bytes()
        check(hashlib.sha256(raw).hexdigest() == meta["sha256"] and len(raw) == meta["size_bytes"], path)
    for name, pin in manifest["source_hashes"].items():
        if name == "C/live.jsonl":
            path = log
        elif name in {"inputs.json", "by-query.csv"}:
            path = E/"audit"/name
        elif "/" not in name:
            path = E/"labels"/name
        else:
            path = E/"benchmark"/Path(name).name
        check(hashlib.sha256(path.read_bytes()).hexdigest() == pin, name)
    view = load(E/"display/dev54_qrels.json")
    check(view["judged"] == judged and view["required_groups"] == groups, "display labels")
    rows = [json.loads(x) for x in log.open("rb") if x.strip()]
    check(len(rows) == 216, "log length")
    for row in rows:
        check(row["source_manifest_sha256"] == manifest["source_hashes"]["demo_v10_cand/source-manifest.json"], "source")
    summary, details = score(rows)
    dashboard = load(E/"display/dev54_dashboard.json")
    for row in summary:
        displayed = next(x for x in dashboard["summary_c"] if x["mode"] == row["mode"])
        for key, value in row.items():
            check(displayed[key] == value, (row["mode"], key, value, displayed[key]))
    with (E/"benchmark/per-query.csv").open(encoding="utf-8-sig", newline="") as f:
        saved = {(x["mode"], x["qid"]): x for x in csv.DictReader(f) if x["variant"] == "C"}
    for item in details:
        stored = saved[item["mode"], item["qid"]]
        for k in ("top10", "card_status", "r5", "r10", "mrr", "ndcg"):
            check(stored[k] == str(item[k]), (item["qid"], k))
    print(f"Matched {len(queries)} questions, {len(details)} responses and four displayed rows.")
    return summary, details


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--log", type=Path, default=ROOT/".runtime/v105/dev54-http.jsonl")
    cli.add_argument("--out", type=Path, required=True)
    args = cli.parse_args()
    summary, details = replay(args.log)
    from score_dev54 import save
    args.out.mkdir(parents=True, exist_ok=False)
    save(args.out/"recalculated.csv", summary)
    save(args.out/"per-query.csv", details)
