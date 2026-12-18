"""Prepare the two immutable v10 archives; no model download, reindexing or overwrite."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import stat
import tempfile
import zipfile

PINS = {
    "bundle": "8f5ed682c7192619eb4032092f4206508454dfa706702b458ff771215f849566",
    "dense": "d27e5949026fdb08e5325d52098657a3d000f4df11bd5b4bff8b2d37fd83b02b",
}
MANIFESTS = {
    "dataset/candidate_manifest.json": "2979da70ad465bca9be0f26573b70648b05ae8c2eb9cd113365ab702bee4bb50",
    "bm25/index_manifest.json": "3e95ea60b8036eb531ac6a91a1a3651dbe322c851cc5e97fb3a7efa3dcc6513e",
    "dense/dense_manifest.json": "3ad2f344430f6088966d1dc9c99ff44f4e08fccd30f2f1a1dbb743e46998c362",
}

def digest(path):
    h = sha256()
    with Path(path).open("rb") as stream:
        for data in iter(lambda: stream.read(1 << 20), b""):
            h.update(data)
    return h.hexdigest()

def unpack(archive, destination, prefix=None):
    root = Path(destination).resolve()
    seen = set()
    with zipfile.ZipFile(archive) as package:
        for item in package.infolist():
            name = item.filename.replace("\\", "/")
            parts = name.rstrip("/").split("/")
            key = name.rstrip("/").casefold()
            if (name.startswith("/") or ":" in name or "\x00" in name
                    or any(p in {"", ".", ".."} for p in parts) or key in seen
                    or (item.create_system == 3 and stat.S_ISLNK(item.external_attr >> 16))):
                raise ValueError("Unsafe or duplicate ZIP member: " + item.filename)
            seen.add(key)
            if prefix and parts[0] != prefix:
                raise ValueError("Unexpected ZIP root: " + name)
            target = root.joinpath(*parts)
            if not target.resolve().is_relative_to(root):
                raise ValueError("ZIP path escape")
            if item.is_dir() or name.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
                continue
            if target.exists():
                raise ValueError("ZIP member overwrite: " + name)
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(item) as source, target.open("wb") as output:
                shutil.copyfileobj(source, output)

def check(root):
    for name, expected in MANIFESTS.items():
        if digest(root / name) != expected:
            raise ValueError("Wrong manifest SHA-256: " + name)

def prepare(bundle, dense, destination):
    for label, path in (("bundle", bundle), ("dense", dense)):
        if digest(path) != PINS[label]:
            raise ValueError("Wrong archive SHA-256: " + label)
    dest = Path(destination).resolve()
    source = Path(__file__).resolve().parents[1] / "demo_v10"
    if dest.is_relative_to(source):
        raise ValueError("Destination must be outside demo_v10 source")
    if dest.exists():
        check(dest)
        return {"state": "already_prepared", "bundle_dir": str(dest)}
    dest.parent.mkdir(parents=True, exist_ok=True)
    temporary = Path(tempfile.mkdtemp(prefix="prepare-v10-", dir=dest.parent))
    try:
        unpack(bundle, temporary)
        unpack(dense, temporary, "dense")
        check(temporary)
        if json.loads((temporary / "dataset/candidate_manifest.json").read_bytes())["targets"] != 2824:
            raise ValueError("Wrong record count")
        temporary.rename(dest)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary)
    return {"state": "prepared", "records": 2824, "bundle_dir": str(dest)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-zip", type=Path, required=True)
    parser.add_argument("--dense-zip", type=Path, required=True)
    parser.add_argument("--destination", type=Path,
                        default=Path(__file__).resolve().parents[1] / "staging/huy-step7-bundle-v10-003")
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.bundle_zip, args.dense_zip, args.destination), ensure_ascii=False))
    except (OSError, ValueError, zipfile.BadZipFile) as error:
        parser.exit(1, "Cannot prepare v10: " + str(error) + "\n")

if __name__ == "__main__":
    main()
