"""Simple integration checks. No model loads, network or ranking changes."""
import ast
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'demo_v10'
EVAL = ROOT / 'evaluation/v105/display'
BUNDLE = ROOT / '.runtime/v105/bundle'


class SimpleIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        old_path = sys.path[:]
        cls.addClassCleanup(sys.path.__setitem__, slice(None), old_path)
        sys.path.insert(0, str(APP))

    def test_eval_rejects_modified_copy(self):
        from app import _load_eval_verified
        key = 'dev54_dashboard.json'
        with tempfile.TemporaryDirectory() as tmp:
            for name in (key, 'eval_manifest.json'):
                shutil.copyfile(EVAL/name, Path(tmp)/name)
            self.assertEqual(len(_load_eval_verified(tmp, key, 1)['summary_c']), 4)
            with (Path(tmp)/key).open('ab') as f:
                f.write(b' ')
            with self.assertRaises(ValueError):
                _load_eval_verified(tmp, key, 2)
            with self.assertRaises(KeyError):
                _load_eval_verified(tmp, '../queries.json', 3)

    def test_explicit_bad_data_stops(self):
        from bundle_loader import resolve_bundle_dir
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {'VTLS_V10_BUNDLE_DIR': str(Path(tmp)/'absent')}):
                with self.assertRaises(FileNotFoundError):
                    resolve_bundle_dir()

    def test_asset_install_does_not_overwrite(self):
        from scripts.prepare_v105 import install
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp)/'external data'
            dst = Path(tmp)/'state'
            src.mkdir()
            (src/'sample').write_bytes(b'a')
            inventory = {'sample': {'bytes': 1, 'sha256': hashlib.sha256(b'a').hexdigest()}}
            install(src, dst, inventory)
            (dst/'sample').write_bytes(b'b')
            with self.assertRaises(ValueError):
                install(src, dst, inventory)
            self.assertEqual((dst/'sample').read_bytes(), b'b')

    def test_retrieval_modules_do_not_reference_labels(self):
        for name in ('ranking', 'intent', 'legal_match', 'compose', 'candidate',
                     'v10_vectors', 'enrichment', 'demo', 'service', 'evidence'):
            tree = ast.parse((APP/f'{name}.py').read_bytes())
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    self.assertNotRegex(node.value, r'(?i)\b(qrels|dev54_qrels|required_groups|expected_citations_hint|VTLS_EVAL_DIR|query_id|qid)\b', name)

    @unittest.skipUnless(BUNDLE.is_dir(), 'External .4 data not installed')
    def test_row_bindings(self):
        import numpy as np
        def read(rel):
            with (BUNDLE/rel).open(encoding='utf8') as f:
                return [json.loads(line) for line in f]
        frames = read('dataset/target_frames.jsonl')
        bm = read('bm25/document_mapping.jsonl')
        dense = read('dense/records.jsonl')
        for records in (frames, bm, dense):
            self.assertEqual(len(records), 2830)
            self.assertEqual(len({x['record_id'] for x in records}), 2830)
        self.assertEqual({x['record_id'] for x in frames}, {x['record_id'] for x in bm})
        a = np.load(BUNDLE/'dense/embeddings.npy', allow_pickle=False)
        self.assertEqual(a.shape, (2830, 1024))
        self.assertEqual(a.dtype, np.float32)
        self.assertTrue(np.isfinite(a).all())
        self.assertTrue(np.allclose(np.linalg.norm(a, axis=1), 1, atol=1e-5))
        for i, (doc, vec) in enumerate(zip(bm, dense)):
            self.assertEqual(doc['internal_doc_id'], i)
            for key in ('record_id', 'record_type', 'internal_doc_id', 'source_id',
                        'unit_id', 'content_sha256', 'payload_sha256', 'citation_path'):
                self.assertEqual(doc[key], vec[key])
            self.assertEqual(hashlib.sha256(a[i].tobytes()).hexdigest(), vec['row_vector_sha256'])


if __name__ == '__main__':
    unittest.main()
