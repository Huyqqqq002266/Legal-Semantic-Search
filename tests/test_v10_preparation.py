"""Archive guards, using fixtures only; no corpus or model needed."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
import zipfile

spec = importlib.util.spec_from_file_location("prepare_v10", Path(__file__).resolve().parents[1] / "scripts/prepare_demo_v10.py")
prepare = importlib.util.module_from_spec(spec)
spec.loader.exec_module(prepare)

class V10PreparationTests(unittest.TestCase):
    def test_windows_dense_separator_preserves_bytes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = root / "dense.zip"
            with zipfile.ZipFile(archive, "w") as package:
                package.writestr("dense\\records.jsonl", b"fixture\n")
            prepare.unpack(archive, root / "out", "dense")
            self.assertEqual((root / "out/dense/records.jsonl").read_bytes(), b"fixture\n")

    def test_traversal_and_collisions_rejected(self):
        for names in [("dense\\..\\escape",), ("dense/a", "dense\\a"), ("C:/dense/a",)]:
            with self.subTest(names=names), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                archive = root / "bad.zip"
                with zipfile.ZipFile(archive, "w") as package:
                    for name in names:
                        package.writestr(name, b"fixture")
                with self.assertRaises(ValueError):
                    prepare.unpack(archive, root / "out", "dense")
                self.assertFalse((root / "escape").exists())

    def test_bad_hash_preserves_existing_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad = root / "wrong.zip"
            bad.write_bytes(b"wrong archive")
            dest = root / "bundle"
            dest.mkdir()
            marker = dest / "keep"
            marker.write_text("original")
            with self.assertRaisesRegex(ValueError, "archive SHA-256"):
                prepare.prepare(bad, bad, dest)
            self.assertEqual(marker.read_text(), "original")
