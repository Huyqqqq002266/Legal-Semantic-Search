"""Install immutable 8536 data from a local directory, without downloading or overwriting."""
import argparse
import hashlib
import json
import shutil
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT = ROOT / '.runtime' / 'v105' / 'bundle'


def validate(base, inventory):
    for name, expected in inventory.items():
        path = (base / name).resolve()
        if not path.is_relative_to(base.resolve()) or not path.is_file():
            raise ValueError(f'Missing or out-of-root asset: {name}')
        with path.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        if path.stat().st_size != expected['bytes'] or digest != expected['sha256']:
            raise ValueError(f'Asset mismatch: {name}')


def install(source, destination, inventory):
    validate(source, inventory)
    if destination.exists():
        validate(destination, inventory)
        return
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        stage = Path(tmp) / 'bundle'
        for name in inventory:
            path = stage / name
            path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source / name, path)
        validate(stage, inventory)
        stage.rename(destination)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--from-dir', type=Path, required=True)
    cli.add_argument('--dest', type=Path, default=DEFAULT)
    cli.add_argument('--check-cache', type=Path, help='Also verify the original HF hub files, without copying weights')
    args = cli.parse_args()
    manifest = json.loads((ROOT/'config/v105-assets.json').read_bytes())
    assets = manifest['files']
    if args.check_cache:
        validate(args.check_cache.resolve(), manifest['model_cache_files'])
        print('Model snapshot bytes matched the Simple handoff.')
    install(args.from_dir.resolve(), args.dest.resolve(), assets)
    print(f'Validated {len(assets)} files in {args.dest}')
