"""Validate actual sealed corpus/mapping/vector bindings; no model inference or qrels."""
import json
from pathlib import Path
import sys
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / 'portable'))
from prepare import prepare, verify_bundle


def main():
    bundle = prepare()
    sys.path.insert(0, str(bundle / 'dataset'))
    from consumer import Consumer
    consumer = Consumer(bundle / 'dataset')
    report = consumer.validate()
    mapping = [json.loads(line) for line in (bundle / 'bm25/document_mapping.jsonl').read_bytes().splitlines()]
    if set(consumer.targets) != {r['record_id'] for r in mapping}:
        raise ValueError('Corpus IDs differ from index mapping')
    import numpy as np
    dense = bundle / 'dense'
    vectors = np.load(dense / 'embeddings.npy', allow_pickle=False)
    if vectors.shape != (2374, 1024) or vectors.dtype != np.float32 or not np.isfinite(vectors).all():
        raise ValueError('Dense shape/dtype/finite check failed')
    print(json.dumps({**verify_bundle(bundle), **report, 'vector_shape': list(vectors.shape),
                      'legal_verified': False}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
