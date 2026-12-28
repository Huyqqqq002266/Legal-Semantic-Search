"""Prepare only the 15 approved BGE files. Offline unless --download is supplied."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import tempfile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]


def verify(path, meta):
    if not path.is_file() or path.stat().st_size != meta["bytes"]:
        raise ValueError(f"Missing or wrong size: {path}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != meta["sha256"]:
            raise ValueError(f"Wrong SHA-256: {path}")


def prepare(cache, inventory, source=None, download=False):
    cache = cache.resolve()
    count = 0
    for name, meta in inventory.items():
        target = cache / name
        if not target.resolve().is_relative_to(cache):
            raise ValueError(f"Path outside cache: {name}")
        if target.exists() or target.is_symlink():
            verify(target, meta)
            continue
        if not source and not download:
            raise ValueError(f"Missing {name}. Supply --from-hub for offline installation or --download.")
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            tmp = Path(folder) / "incoming"
            if source:
                src = (source / name).resolve()
                if not src.is_relative_to(source.resolve()):
                    raise ValueError(f"Model path outside source hub: {name}")
                shutil.copyfile(src, tmp)
            else:
                prefix, snapshots, rev, filename = name.split("/", 3)
                if not prefix.startswith("models--BAAI--") or snapshots != "snapshots" or len(rev) != 40:
                    raise ValueError(f"Unexpected model layout: {name}")
                model = prefix.split("--")[-1]
                url = f"https://huggingface.co/BAAI/{model}/resolve/{rev}/{filename}"
                print(f"GET {url}", flush=True)
                with urlopen(url, timeout=120) as stream, tmp.open("xb") as output:
                    shutil.copyfileobj(stream, output, 1 << 20)
            verify(tmp, meta)
            if target.exists():
                raise FileExistsError(target)
            tmp.rename(target)
            count += 1
    print(f"Verified {len(inventory)} pinned model files, added {count}. No revision fallback.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--cache", type=Path, default=ROOT / ".model-cache-v10")
    group = cli.add_mutually_exclusive_group()
    group.add_argument("--from-hub", type=Path)
    group.add_argument("--download", action="store_true")
    args = cli.parse_args()
    inventory = json.loads((ROOT/"config/v105-assets.json").read_bytes())["model_cache_files"]
    try:
        prepare(args.cache, inventory, args.from_hub, args.download)
    except (OSError, ValueError) as error:
        cli.exit(1, f"{error}\nNo replacement of existing files. Check connectivity or use a separate verified cache.\n")
