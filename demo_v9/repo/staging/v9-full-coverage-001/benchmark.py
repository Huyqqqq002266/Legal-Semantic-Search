"""Measure isolated v8/v9 HTTP runs with frozen benchmark settings and diagnostic experiments."""
import argparse
import csv
from hashlib import file_digest
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
import sys
from threading import Thread
from time import monotonic, perf_counter, sleep
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
STAGING = HERE.parent
ROOT = STAGING.parent
V8 = STAGING/'next-corpus-expansion-001/portable-001'
V8_UI = STAGING/'project2-v8-integration-001'
LIVE_V8 = STAGING/'v8-live-benchmark-001'
QUESTIONS = STAGING/'project2-accuracy-001/reference/demo/evaluation/questions.csv'
QUESTIONS_SHA = '98a02c1229a66f7a7260b304118cc32a4e2ef91d2af6612bd790f4c0e4bc7449'
BASELINE_PINS = {'top_k': 10, 'law_id': None, 'guided': False, 'prefer_penalties': False, 'prefer_conditions': False}
MODES = ('bm25', 'dense', 'hybrid', 'hybrid_rerank')
WARMUP = ('PT-001', 'PT-050', 'PT-085')
TIMEOUT = 120


def sha(path):
    with path.open('rb') as stream:
        return file_digest(stream, 'sha256').hexdigest()


def load(path):
    return json.loads(path.read_bytes())


def jsonl(path):
    return [json.loads(raw) for raw in path.read_bytes().splitlines()]


def save(path, value):
    with path.open('x', encoding='utf-8') as f:
        json.dump(value, f, ensure_ascii=False, indent=2, allow_nan=False)
        f.write('\n')


def cases():
    assert sha(QUESTIONS) == QUESTIONS_SHA
    with QUESTIONS.open(encoding='utf-8-sig', newline='') as f:
        records = list(csv.DictReader(f))
    assert len(records) == len({x['query_id'] for x in records}) == 100
    return records


def configure(version):
    path, dense_path = (V8, V8_UI/'dense-v8-001') if version == 'v8' else (HERE, HERE/'dense')
    sys.path[:0] = [str(path/'dataset'), str(path), str(V8_UI), str(ROOT)]
    from rebuild import open_bm25
    from v8_models import VectorRuntime
    active = SimpleNamespace()
    active.adapter, active.state = open_bm25(path/'bm25')
    vectors = VectorRuntime()
    vectors.load(active, dense_path)
    print('Runtime', version, vectors.statuses, flush=True)
    return active, vectors, dense_path


def pairs_with_context(active, hits, tokenizer, query):
    state = active.state
    candidate_projection = list(state['projected'])
    for hit in hits:
        detail = state['consumer'].read(hit['record_id'])
        i = hit['internal_doc_id']
        base = candidate_projection[i]['text_for_search']
        additions = []
        for attached in detail['required_read'].get('unit_reads', []):
            unit = attached['unit']
            for field in ('title', 'text_original'):
                snippet = unit.get(field)
                if snippet and snippet not in base and snippet not in additions:
                    additions.append(snippet)
        full_text = '\n\n'.join([base, *additions])
        if len(tokenizer.encode(query, text_pair=full_text, truncation=False)) > 1024:
            raise ValueError('Required-read context exceeds 1024 model tokens')
        candidate_projection[i] = {**candidate_projection[i], 'text_for_search': full_text}
    return {**state, 'projected': candidate_projection}, sum(
        original['text_for_search'] != altered['text_for_search']
        for original, altered in zip(state['projected'], candidate_projection, strict=True)
    )


def service(active, vectors):
    from fastapi import FastAPI, HTTPException
    from typing import Literal
    from pydantic import BaseModel

    app = FastAPI()
    state = active.state
    manifest = state['manifest']

    class Payload(BaseModel):
        mode: Literal['bm25', 'dense', 'hybrid', 'hybrid_rerank']
        query: str
        top_k: int = 10
        law_id: str | None = None
        guided: bool = False
        prefer_penalties: bool = False
        prefer_conditions: bool = False
        rrf_k: Literal[20, 60, 120] = 60
        pool_depth: Literal[10, 20, 30] = 10
        full_context: bool = False

    @app.get('/status')
    def status():
        return {'dataset': manifest['dataset_version'], 'index': manifest['index_version'],
                'mapping_count': len(state['mapping']), 'model_ready': vectors.statuses,
                'dense_binding': vectors.provenance}

    @app.post('/api/search')
    def search(payload: Payload):
        query, mode = payload.query, payload.mode
        if any(getattr(payload, k) != v for k, v in BASELINE_PINS.items()) or not query.strip():
            raise HTTPException(422, 'Wrong frozen benchmark profile')
        if mode != 'bm25' and vectors.statuses[mode]['phase'] != 'ready':
            raise HTTPException(503, vectors.statuses[mode])
        candidate_ids, components, changed = None, None, None
        if mode == 'bm25':
            hits = active.adapter.search_loaded(state, query, top_k=10)['results']
        elif payload.rrf_k == 60 and payload.pool_depth == 10 and not payload.full_context:
            hits, trace = vectors.search(mode, query, 10, None)
            candidate_ids = trace['hybrid_candidate_ids'] if trace else None
        else:
            if mode not in {'hybrid', 'hybrid_rerank'}:
                raise HTTPException(422, 'Only Hybrid profiles can be varied')
            hf = vectors.hf
            pool = hf.search_hybrid_rrf(active.adapter, state, vectors.dense, vectors.encoder, query,
                                        top_k=10, rrf_pool_k=payload.pool_depth, rrf_k=payload.rrf_k)['rrf_top_pool']
            candidate_ids = [hit['record_id'] for hit in pool]
            components = [{field: hit[field] for field in ('record_id', 'bm25_rank', 'dense_rank', 'rrf_rank', 'rrf_score')}
                          for hit in pool]
            if mode == 'hybrid':
                hits = pool[:10]
            else:
                try:
                    ranked_state, changed = pairs_with_context(active, pool, vectors.reranker['tokenizer'], query) if payload.full_context else (state, 0)
                except ValueError as error:
                    raise HTTPException(422, str(error)) from error
                hits = hf.rerank_rrf_candidates(ranked_state, vectors.reranker, query, pool, top_k=10)['results']
        return {'executed_mode': mode, 'dataset': manifest['dataset_version'], 'index': manifest['index_version'],
                'candidates': candidate_ids, 'candidate_components': components, 'extra_context_candidates': changed,
                'answer_status': 'related' if hits else 'no_matches', 'selected_excerpt': None,
                'hits': [{k: h.get(k) for k in ('rank', 'record_id', 'score', 'score_type', 'citation_path', 'law_id')} for h in hits]}

    return app


def request(port, path, data=None):
    start = perf_counter()
    http = HTTPConnection('127.0.0.1', port, timeout=TIMEOUT)
    code = None
    try:
        http.request('POST' if data is not None else 'GET', path,
                     body=None if data is None else json.dumps(data, ensure_ascii=False).encode(),
                     headers={'Content-Type': 'application/json'})
        response = http.getresponse()
        code = response.status
        payload = response.read()
        return code, round(1000 * (perf_counter()-start), 3), json.loads(payload), None
    except (OSError, ValueError) as err:
        return code, round(1000 * (perf_counter()-start), 3), {}, 'timeout' if isinstance(err, TimeoutError) else str(err)
    finally:
        http.close()


def collect(port, output, records, state, profiles):
    base = state['manifest']
    evaluated = []
    with output.open('x', encoding='utf-8', buffering=1) as log:
        for name, profile, batch, warmups in profiles:
            print(f'{name}: {len(batch)} measured', flush=True)
            for phase, questions in (('warmup', warmups), ('measurement', batch)):
                for i, case in enumerate(questions, 1):
                    payload = {**BASELINE_PINS, **profile, 'query': case['query']}
                    code, elapsed, data, err = request(port, '/api/search', payload)
                    if code != 200:
                        err = err or ('timeout' if code in {408, 504} else str(data.get('detail', f'HTTP {code}')))
                    elif data.get('executed_mode') != profile['mode'] or data.get('dataset') != base['dataset_version'] or data.get('index') != base['index_version']:
                        err = 'mode_or_corpus_mismatch'
                    hits = data.get('hits', [])
                    ids = [h['record_id'] for h in hits]
                    expected_type = {'bm25': 'bm25s_lucene', 'dense': 'bge_m3_cosine',
                                     'hybrid': f"rrf_k{payload.get('rrf_k', 60)}",
                                     'hybrid_rerank': 'bge_reranker_v2_m3_logit'}[profile['mode']]
                    if not err and (len(set(ids)) != len(ids) or any(rid not in records for rid in ids)
                                    or [h['rank'] for h in hits] != list(range(1, len(hits)+1)) or len(ids) > 10
                                    or any(h['score_type'] != expected_type for h in hits)):
                        err = 'invalid_membership_or_ranks'
                    row = {'phase': phase, 'profile': name, 'query_id': case['query_id'], 'request': payload,
                           'http_status': code, 'http_ms': elapsed, 'status': 'timeout' if err == 'timeout' else 'error' if err else 'ok',
                           'error': err, 'response': data, 'hits': hits if not err else []}
                    log.write(json.dumps(row, ensure_ascii=False, allow_nan=False)+'\n')
                    if phase == 'measurement':
                        evaluated.append(row)
                        if i % 10 == 0 or err:
                            print(f'{name} {i}/{len(batch)} {elapsed:.0f} ms {err or "ok"}', flush=True)
    return evaluated


def main(version, variant, output=None):
    os.environ.setdefault('HF_HOME', str(STAGING/'huy-hybrid-v6-qa-001/model-cache'))
    os.environ['HF_HUB_OFFLINE'] = '1'
    path = output.resolve() if output is not None else HERE/f'{version}-{variant}'
    path.mkdir()
    q = cases()
    by_id = {r['query_id']: r for r in q}
    probes = load(HERE/'probes.json')
    guards = load(HERE/'guardcases.json')
    active, vectors, dense = configure(version)
    state = active.state
    records = state['consumer'].targets
    import uvicorn
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(('127.0.0.1', 0))
        port = listener.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(service(active, vectors), log_level='error', access_log=False))
        thread = Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        thread.start()
        until = monotonic() + 15
        while not server.started and monotonic() < until:
            sleep(.05)
        if not server.started:
            raise RuntimeError('Isolated HTTP server did not start')
        status, _, state_binding, err = request(port, '/status')
        if status != 200:
            raise RuntimeError(f'Benchmark endpoint not available {err}')
        save(path/'manifest.json', {'endpoint': f'http://127.0.0.1:{port}/api/search', 'version': version,
             'profile': variant, 'questions_sha256': sha(QUESTIONS), 'probes_sha256': sha(HERE/'probes.json'),
             'guardcases_sha256': sha(HERE/'guardcases.json'),
             'index_manifest_sha256': sha(state['root']/'index_manifest.json'),
             'dataset_manifest_sha256': sha(state['consumer'].root/'candidate_manifest.json'),
             'dense_manifest_sha256': sha(dense/'dense_manifest.json') if (dense/'dense_manifest.json').is_file() else None,
             'reported_binding': state_binding, 'pins': BASELINE_PINS, 'timeout_seconds': TIMEOUT,
             'model_load_excluded': True, 'client_concurrency': 1, 'model_threads': 4})
        try:
            if variant == 'development':
                # Check the candidate gap first. These are development queries, excluded from independent acceptance.
                eligible = [r for r in q if r['query_id'] != 'PT-039' and r['expected_record_id']]
                rrfs = collect(port, path/'rrf.jsonl', records, state, [
                    (f'rrf-{k}', {'mode': 'hybrid', 'rrf_k': k, 'pool_depth': 30}, eligible, []) for k in (20, 60, 120)])
                cohort = {r['query_id']: r for r in eligible}
                full_members = required_units(state['consumer'])
                opportunities = [cohort[row['query_id']] for row in rrfs if row['profile'] == 'rrf-60' and row['status'] == 'ok'
                                 and matching_ranks(cohort[row['query_id']], row['response']['candidates'], full_members)
                                 and not matching_ranks(cohort[row['query_id']], [h['record_id'] for h in row['hits']], full_members)]
                controls = [r for r in eligible if r not in opportunities][::20][:4]
                sample = opportunities[:6]+controls
                profiles = [('rerank-original-10', {'mode': 'hybrid_rerank'}, sample, []),
                            ('rerank-context-10', {'mode': 'hybrid_rerank', 'full_context': True}, sample, [])]
                if opportunities:
                    profiles.extend([
                        ('rerank-original-30', {'mode': 'hybrid_rerank', 'pool_depth': 30}, sample, []),
                        ('rerank-context-30', {'mode': 'hybrid_rerank', 'full_context': True, 'pool_depth': 30}, sample, []),
                    ])
                save(path/'sample.json', {'candidate_gap_at_k60': [r['query_id'] for r in opportunities],
                                         'measured': [r['query_id'] for r in sample]})
                collect(port, path/'reranker.jsonl', records, state, profiles)
            else:
                batches = []
                for mode in MODES:
                    test = q if variant == 'baseline' else q if mode != 'hybrid_rerank' else [by_id[i] for i in WARMUP]
                    batches.append((mode, {'mode': mode}, test+probes+(guards if version == 'v9' else []),
                                    [by_id[i] for i in WARMUP]))
                collect(port, path/'queries.jsonl', records, state, batches)
        finally:
            server.should_exit = True
            thread.join(timeout=4)
    save(path/'completed.json', {'complete': True})


def required_units(consumer):
    return {rid: set(member['required_unit_ids']) for rid, member in consumer.targets.items()}


def matching_ranks(case, ids, member_units):
    required = set(filter(None, case['required_unit_ids'].split(';')))
    return [i for i, rid in enumerate(ids, 1) if (required <= member_units[rid] if required else rid == case['expected_record_id'])]


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('version', choices=['v8', 'v9'])
    cli.add_argument('variant', choices=['baseline', 'recheck', 'development'])
    cli.add_argument('--output', type=Path, help='A new output directory for replay')
    args = cli.parse_args()
    main(args.version, args.variant, args.output)
