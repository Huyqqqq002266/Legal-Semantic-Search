"""Explicit one-time download; demo startup itself stays offline."""
import argparse
from pathlib import Path

MODELS = [
    ("BAAI/bge-m3", "5617a9f61b028005a4858fdac845db406aefb181"),
    ("BAAI/bge-reranker-v2-m3", "953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e"),
]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, default=Path(".model-cache-v10"))
    args = parser.parse_args()
    from huggingface_hub import snapshot_download
    for model, revision in MODELS:
        print(snapshot_download(repo_id=model, revision=revision, cache_dir=str(args.cache.resolve())), flush=True)

if __name__ == "__main__":
    main()
