"""Deployment fixtures. Never write to the real bundle or cache."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from scripts.install_v105 import install
from scripts.prepare_v105_models import prepare


def meta(data):
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


class DeploymentTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'test root'
        (self.root/'config').mkdir(parents=True)
        self.folder = Path(tmp.name)/'zips'
        self.folder.mkdir()
        self.model = 'models--BAAI--name/snapshots/' + 'a' * 40 + '/model.bin'

    def package(self, key='demo/file.txt', corrupt=False):
        archive = self.folder/'fixture.zip'
        specs = {key: meta(b'hello')}
        with zipfile.ZipFile(archive, 'w') as z:
            z.writestr(key, b'other' if corrupt else b'hello')
            z.writestr('MANIFEST.json', json.dumps(dict(version='test', files=specs)))
        config = {archive.name: dict(version='test', file_count=1, **meta(archive.read_bytes()))}
        (self.root/'config/v105-packages.json').write_text(json.dumps(dict(packages=config)))
        return archive

    def test_historical_guide_is_verified_separately(self):
        name = 'docs/evaluation/V10_SUMMARY.md'
        current = self.root / name
        current.parent.mkdir(parents=True)
        current.write_bytes(b'current guide')
        self.package(name)
        install(self.folder, self.root)
        history = self.root / '.runtime/v105/history/V10_SUMMARY.md'
        self.assertEqual(history.read_bytes(), b'hello')
        history.write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            install(self.folder, self.root)
        self.assertEqual(current.read_bytes(), b'current guide')

    def test_valid_rerun_and_changed_target(self):
        self.package()
        install(self.folder, self.root)
        install(self.folder, self.root)
        target = self.root/'demo/file.txt'
        target.write_bytes(b'wrong')
        with self.assertRaises(ValueError):
            install(self.folder, self.root)
        self.assertEqual(target.read_bytes(), b'wrong')

    def test_no_install_if_bad_archive_or_member(self):
        archive = self.package(corrupt=True)
        with self.assertRaises(ValueError):
            install(self.folder, self.root)
        archive.write_bytes(b'bad zip')
        with self.assertRaises(ValueError):
            install(self.folder, self.root)
        self.assertFalse((self.root/'demo').exists())

    def test_missing_and_unsafe_path(self):
        self.package('../escaped')
        with self.assertRaises(ValueError):
            install(self.folder, self.root)
        with self.assertRaises(FileNotFoundError):
            install(self.root, self.root)

    def test_missing_and_tampered_models(self):
        inv = {self.model: meta(b'good')}
        with self.assertRaises(ValueError):
            prepare(self.root, inv)
        path = self.root/self.model
        path.parent.mkdir(parents=True)
        path.write_bytes(b'bad!')
        with self.assertRaises(ValueError):
            prepare(self.root, inv, download=True)
        self.assertEqual(path.read_bytes(), b'bad!')

    def test_cache_never_refetched(self):
        src = self.folder/self.model
        src.parent.mkdir(parents=True)
        src.write_bytes(b'good')
        with patch('scripts.prepare_v105_models.urlopen') as fetch:
            prepare(self.root, {self.model: meta(b'good')}, source=self.folder)
            prepare(self.root, {self.model: meta(b'good')}, download=True)
            fetch.assert_not_called()
        self.assertFalse((self.root/self.model).samefile(src))
