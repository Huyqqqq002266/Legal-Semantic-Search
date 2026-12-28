"""Install the three locked V105 archives into a working tree or a source-only snapshot."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import shutil
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def check(path, spec):
    if path.stat().st_size != spec["bytes"] or digest(path) != spec["sha256"]:
        raise ValueError(f"Size/SHA-256 mismatch: {path}")


def stage(archive, spec, temp, root):
    check(archive, spec)
    with zipfile.ZipFile(archive) as z:
        info = json.loads(z.read("MANIFEST.json"))
        files = info["files"]
        names = z.namelist()
        if (len(names) != len(set(n.casefold() for n in names))
                or set(names) != set(files) | {"MANIFEST.json"}
                or len(files) != spec["file_count"] or info["version"] != spec["version"]):
            raise ValueError(f"Invalid package inventory: {archive}")
        todo = []
        for name, meta in files.items():
            p = PurePosixPath(name)
            if (p.is_absolute() or '..' in p.parts or ':' in name or '\\' in name
                    or name != p.as_posix() or name.endswith(('.', ' '))):
                raise ValueError(f"Invalid entry: {name}")
            if name == "USAGE.md":
                if hashlib.sha256(z.read(name)).hexdigest() != meta["sha256"]:
                    raise ValueError("Corrupt usage notes")
                continue
            # The frozen evaluation ZIP carries Variant C documentation.
            # Keep those exact bytes separate from the current Git guide.
            dest = (root / ".runtime/v105/history/V10_SUMMARY.md"
                    if name == "docs/evaluation/V10_SUMMARY.md" else root / p)
            if not dest.resolve().is_relative_to(root.resolve()):
                raise ValueError(f"Path outside destination: {name}")
            path = temp / p
            path.parent.mkdir(exist_ok=True, parents=True)
            with z.open(name) as source, path.open("xb") as output:
                shutil.copyfileobj(source, output, 1 << 20)
            check(path, meta)
            if dest.exists():
                check(dest, meta)
            else:
                todo.append((path, dest))
        return todo


def install(folder, root=ROOT):
    specs = json.loads((root / "config/v105-packages.json").read_bytes())["packages"]
    with tempfile.TemporaryDirectory(dir=root) as temp:
        pending = []
        for name, spec in specs.items():
            pending.extend(stage(folder / name, spec, Path(temp), root))
            print(f"SHA-256, CRC and file hashes OK: {name}")
        for path, dest in pending:
            dest.parent.mkdir(parents=True, exist_ok=True)
            if dest.exists():
                raise FileExistsError(dest)
            path.rename(dest)
        print(f"Installed {len(pending)} files. Identical files left unchanged.")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--packages", type=Path, required=True)
    args = cli.parse_args()
    try:
        install(args.packages)
    except (OSError, KeyError, ValueError, zipfile.BadZipFile) as exc:
        cli.exit(1, f"{exc}\nCheck all three packages and existing files. Use a fresh destination if needed.\n")
