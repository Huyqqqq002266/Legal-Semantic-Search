"""Portable assembly checks; no labels, artifacts or model weights are required."""
import importlib.util
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('v9_prepare_fixture', ROOT / 'portable/prepare.py')
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)


class PreparationTests(unittest.TestCase):
    def test_frozen_source_is_complete(self):
        self.assertEqual(prepare.verify_source(), 30)

    def test_pins_describe_2374_not_139(self):
        data = prepare.metadata()
        self.assertEqual(data['dataset']['targets'], 2374)
        self.assertEqual(sum(data['dataset']['source_counts'].values()), 2374)
        self.assertEqual(len(data['dataset']['source_counts']), 7)
        self.assertEqual(data['dataset']['snapshot_date'], '2025-01-01')
        self.assertFalse(data['dataset']['release_eligible'])
        self.assertFalse(data['legal_verified'])

    def test_archive_traversal_and_windows_paths_are_rejected(self):
        for bad in ['../escape', '/absolute', 'C:/drive', 'folder\\file']:
            with self.subTest(bad=bad), io.BytesIO() as stream:
                with zipfile.ZipFile(stream, 'w') as z:
                    z.writestr(bad, 'fixture')
                stream.seek(0)
                with zipfile.ZipFile(stream) as z, self.assertRaises(ValueError):
                    list(prepare.safe_members(z))

    def test_symlink_archive_member_is_rejected(self):
        with io.BytesIO() as stream:
            with zipfile.ZipFile(stream, 'w') as z:
                info = zipfile.ZipInfo('symlink')
                info.create_system = 3
                info.external_attr = 0o120777 << 16
                z.writestr(info, '/external')
            stream.seek(0)
            with zipfile.ZipFile(stream) as z, self.assertRaises(ValueError):
                list(prepare.safe_members(z))

    def test_missing_artifacts_do_not_create_partial_bundle(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / 'bundle'
            with patch.object(prepare, 'TARGET', target), patch.dict('os.environ', {'VTLS_V9_ARTIFACTS': tmp, 'VTLS_V9_BASELINE_ZIP': ''}):
                with self.assertRaises(FileNotFoundError):
                    prepare.prepare()
                self.assertFalse(target.exists())

    def test_wrong_archive_is_rejected_before_extracting(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'wrong.zip'
            with zipfile.ZipFile(path, 'w') as z:
                z.writestr('fixture', 'fixture')
            dest = Path(tmp) / 'artifacts'
            with self.assertRaisesRegex(ValueError, 'SHA-256'):
                prepare.import_baseline(path, dest)
            self.assertFalse(dest.exists())

    def test_modified_frozen_source_fails_verification(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'file.py').write_text('changed')
            (root / 'source-manifest.json').write_text(json.dumps({'files': [
                {'path': 'file.py', 'bytes': 7, 'sha256': '0' * 64}]}))
            with patch.object(prepare, 'ROOT', root), self.assertRaisesRegex(ValueError, 'Frozen source changed'):
                prepare.verify_source()


if __name__ == '__main__':
    unittest.main()
