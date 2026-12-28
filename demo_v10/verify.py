"""Check the demo source inventory and its local v10 bundle without loading models."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from bundle_loader import load_bundle_adapter, resolve_bundle_dir


ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "source-manifest.json"
SCHEMA = "vtls-demo-v10-source.v1"


def source_inventory():
    inventory = {}
    for path in sorted(ROOT.rglob("*")):
        ref = path.relative_to(ROOT)
        if path == MANIFEST or any(part in {".runtime", ".git", ".pytest_cache", "__pycache__"} for part in ref.parts):
            continue
        if not path.is_file():
            continue
        if not path.resolve().is_relative_to(ROOT) or path.is_symlink():
            raise ValueError(f"Source file leaves the demo: {ref}")
        data = path.read_bytes()
        inventory[ref.as_posix()] = {"size_bytes": len(data), "sha256": sha256(data).hexdigest()}
    return inventory


def verify_source():
    manifest = json.loads(MANIFEST.read_bytes())
    if manifest.get("schema") != SCHEMA:
        raise ValueError("Wrong demo source manifest schema")
    actual = source_inventory()
    expected = manifest["files"]
    mismatch = sorted(path for path in actual.keys() | expected.keys() if actual.get(path) != expected.get(path))
    if mismatch:
        raise ValueError("Demo source manifest mismatch: " + ", ".join(mismatch))
    return actual


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--bundle-dir", type=Path)
    args = cli.parse_args()
    inventory = verify_source()
    bundle = resolve_bundle_dir(args.bundle_dir)
    adapter, pins = load_bundle_adapter(bundle)
    state = adapter.open_bm25(bundle / "bm25", bundle / "dataset")
    state["consumer"].validate()
    dense = {"present": False}
    if (bundle / "dense").exists():
        from v10_vectors import check_dense

        manifest, digest, matrix, _ = check_dense(bundle, state)
        dense = {"present": True, "manifest_sha256": digest, "shape": list(matrix.shape),
                 "row_order_sha256": manifest["row_order_sha256"]}
    print(json.dumps({"valid": True, "source_files": len(inventory), "bundle_pins": pins,
                      "records": len(state["mapping"]), "dense": dense}, ensure_ascii=False))


if __name__ == "__main__":
    main()
