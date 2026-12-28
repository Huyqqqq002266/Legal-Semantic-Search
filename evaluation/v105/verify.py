"""Verify the Dev54 archive, reconstruct all labels and replay A/B/C rankings."""
import csv,json,hashlib,sys
from pathlib import Path
from collections import defaultdict,Counter
sys.dont_write_bytecode=True
root=Path(__file__).resolve().parent
def ensure(cond,err):
    if not cond:raise ValueError(err)
for line in (root/'SHA256SUMS.txt').read_text(encoding='utf-8').splitlines():
    h,name=line.split('  ',1)
    ensure(hashlib.sha256((root/name).read_bytes()).hexdigest()==h,name)
from score_dev54 import qrels,judged,queries,groups,metrics,aggregate,modes,load
def csvrows(fn):
    with (root/fn).open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
original=csvrows('sources/before-ledger.csv')
final=csvrows('sources/Huy-final.csv')
pairs=lambda rows:{(t['key'],t['record_id']) for t in rows}
ensure(len(original)==348 and len(final)==38 and pairs(final)==pairs(csvrows('sources/before-Dev54-5-muc-38-cap.csv')),'Rows')
ensure({t['key'] for t in original if t['grade']=='pending'}=={t['key'] for t in final},'Open keys')
rebuild=defaultdict(dict);required=defaultdict(dict)
for t in original:
    q,k=t['qid'],t['key']
    if t['grade']=='pending':
        votes=[(x['record_id'],int(x['grade_2_1_0_pending'])) for x in final if x['key']==k]
    else:votes=[(i,int(t['grade'])) for i in t['ids'].split('|')]
    for i,v in votes:
        ensure(i and v in [0,1,2] and (i not in rebuild[q] or bool(rebuild[q][i])==bool(v)),k)
        rebuild[q][i]=max(rebuild[q].get(i,0),v)
        if v==2:required[q].setdefault(k,[]).append(i)
ensure(rebuild==judged and required==groups,'Merge')
ensure(Counter(v for d in judged.values() for v in d.values())=={2:237,1:102,0:47},'Grade counts')
rows=csvrows('results/ABC-per-query.csv')
ensure(len(rows)==len({(r['version'],r['mode'],r['qid']) for r in rows})==648,'Ranking count')
for r in csvrows('results/ABC-benchmark.csv'):
    data=[t for t in rows if t['version']==r['version'] and t['mode']==r['mode']]
    ensure({x['qid'] for x in data}==set(queries),'Queries')
    expected=aggregate([metrics(t['qid'],t['top10'].split('|') if t['top10'] else []) for t in data])
    ensure(all(abs(float(r[k])-v)<1e-8 for k,v in expected.items()),'Score')
print('PASS | Dev54 | 348 components | 386 judged pairs | 339 positive | 648 rankings')
