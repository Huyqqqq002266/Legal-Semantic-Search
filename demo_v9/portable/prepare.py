"""Verify the frozen source and assemble its sealed external data, without rebuilding."""
import argparse
import hashlib
import json
import os
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent.parent
TARGET = ROOT / 'repo/staging/project2-structured-candidate-001/bundle'
BASELINE_SHA = 'c144c924cc90a2dbb4b38daa494bf6f278db4e33d3d89120984804300b98318d'


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def metadata():
    return json.loads((ROOT / 'baseline.json').read_bytes())


def verify_source():
    rows = json.loads((ROOT / 'source-manifest.json').read_bytes())['files']
    for row in rows:
        rel = PurePosixPath(row['path'])
        p = ROOT.joinpath(*rel.parts)
        if rel.is_absolute() or '..' in rel.parts or ':' in row['path'] or p.is_symlink() or not p.resolve().is_relative_to(ROOT):
            raise ValueError('Unsafe source inventory path')
        if not p.is_file() or p.stat().st_size != row['bytes'] or sha(p) != row['sha256']:
            raise ValueError('Frozen source changed: ' + row['path'])
    return len(rows)


def safe_members(archive):
    for info in archive.infolist():
        rel = PurePosixPath(info.filename)
        kind = (info.external_attr >> 16) & 0o170000
        if (not info.filename or rel.is_absolute() or '..' in rel.parts or '\\' in info.filename
                or ':' in info.filename or kind == stat.S_IFLNK):
            raise ValueError('Unsafe ZIP member: ' + info.filename)
        yield info, rel


def import_baseline(archive, artifacts):
    archive = Path(archive).resolve()
    if sha(archive) != BASELINE_SHA:
        raise ValueError('Baseline ZIP SHA-256 differs from 8529')
    artifacts.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        for item in metadata()['packages']:
            target = artifacts / Path(item['path']).name
            if target.exists():
                if sha(target) != item['sha256']:
                    raise ValueError('Existing artifact differs: ' + str(target))
                continue
            with tempfile.TemporaryDirectory(dir=artifacts) as tmp:
                p = Path(tmp) / target.name
                with z.open(item['path']) as source, p.open('xb') as output:
                    shutil.copyfileobj(source, output)
                if p.stat().st_size != item['bytes'] or sha(p) != item['sha256']:
                    raise ValueError('Original inner ZIP binding differs')
                os.replace(p, target)
    return artifacts


def verify_bundle(target):
    data = metadata()
    for sub, name, key in [('dataset', 'candidate_manifest.json', 'dataset_manifest_sha256'),
                           ('bm25', 'index_manifest.json', 'index_manifest_sha256'),
                           ('dense', 'dense_manifest.json', 'dense_manifest_sha256')]:
        if sha(target / sub / name) != data['bindings'][key]:
            raise ValueError('Prepared bundle binding differs: ' + sub)
    paths = [('bm25/document_mapping.jsonl', 'bm25'), ('dense/records.jsonl', 'dense')]
    ordered = []
    for path, label in paths:
        rows = [json.loads(line) for line in (target / path).read_bytes().splitlines() if line]
        ids = [r['record_id'] for r in rows]
        if len(ids) != 2374 or len(set(ids)) != 2374:
            raise ValueError('Wrong unique ID count: ' + label)
        ordered.append(ids)
    if ordered[0] != ordered[1]:
        raise ValueError('BM25/Dense record order differs')
    return {'targets': 2374, 'bm25_dense_order_match': True,
            'snapshot': data['dataset']['snapshot_date']}


def prepare():
    verify_source()
    if TARGET.exists():
        verify_bundle(TARGET)
        return TARGET
    artifact_dir = Path(os.environ.get('VTLS_V9_ARTIFACTS', str(ROOT.parent / 'artifacts/v9'))).resolve()
    if os.environ.get('VTLS_V9_BASELINE_ZIP'):
        import_baseline(os.environ['VTLS_V9_BASELINE_ZIP'], artifact_dir)
    packages = []
    for item in metadata()['packages']:
        path = artifact_dir / Path(item['path']).name
        if not path.is_file():
            raise FileNotFoundError('Missing v9 artifact: ' + str(path) + '; use Mo_Demo_V9.cmd --baseline-zip PATH, or see demo_v9/README.md')
        if path.stat().st_size != item['bytes'] or sha(path) != item['sha256']:
            raise ValueError('Sealed ZIP hash/size differs: ' + str(path))
        packages.append(path)
    TARGET.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.prepare-v9-', dir=TARGET.parent) as folder:
        staging = Path(folder) / 'bundle'
        staging.mkdir()
        for path in packages:
            with zipfile.ZipFile(path) as z:
                if z.testzip() is not None:
                    raise ValueError('ZIP CRC failed: ' + str(path))
                for info, rel in safe_members(z):
                    dest = staging.joinpath(*rel.parts)
                    if info.is_dir():
                        dest.mkdir(parents=True, exist_ok=True)
                    else:
                        dest.parent.mkdir(parents=True, exist_ok=True)
                        with z.open(info) as source, dest.open('xb') as output:
                            shutil.copyfileobj(source, output)
        verify_bundle(staging)
        if TARGET.exists():
            raise ValueError('Another preparation created the bundle; retry without overwriting it')
        os.replace(staging, TARGET)
    return TARGET


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--baseline-zip', type=Path)
    cli.add_argument('--artifacts-dir', type=Path)
    args = cli.parse_args()
    if args.baseline_zip:
        os.environ['VTLS_V9_BASELINE_ZIP'] = str(args.baseline_zip.resolve())
    if args.artifacts_dir:
        os.environ['VTLS_V9_ARTIFACTS'] = str(args.artifacts_dir.resolve())
    print(prepare())
