"""Score saved Dev54 HTTP logs without running a model. Python 3.10+."""
from pathlib import Path
from collections import defaultdict
import argparse, hashlib, json, math, csv, statistics
ROOT=Path(__file__).resolve().parent
def load(name):return json.loads((ROOT/name).read_bytes())
def check(cond,msg):
    if not cond:raise ValueError(msg)
def save(path,rows):
    with path.open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def digest(b):return hashlib.sha256(b).hexdigest()
queries=load('labels/queries.json')
qrels=load('labels/qrels.json')
judged=load('labels/judged.json')
groups=load('labels/required_groups.json')
catalog=load('audit/record_hashes.json')
modes=['bm25','dense','hybrid','hybrid_rerank']
check(digest((ROOT/'labels/qrels.json').read_bytes())==load('audit/inputs.json')['qrels'],'Label checksum mismatch')
check(len(qrels)==54 and sum(map(len,qrels.values()))==339 and {q:{r:v for r,v in d.items() if v} for q,d in judged.items()}==qrels,'Label count or values')
check(all({r for ids in groups[q].values() for r in ids}=={r for r,g in d.items() if g==2} for q,d in qrels.items()),'Required groups')
def mapped(q,ids):
    return int(all(set(ids).intersection(rs) for rs in groups[q].values()))
def metrics(q,ids,labels=qrels):
    w=labels[q];ids=ids[:10];grades=[w.get(i,0) for i in ids]
    def dcg(x):return sum((2**v-1)/math.log2(k+2) for k,v in enumerate(x))
    first=next((i for i,v in enumerate(grades,1) if v),0)
    return dict(r5=sum(v>0 for v in grades[:5])/len(w),r10=sum(v>0 for v in grades)/len(w),
        mrr=1/first if first else 0,ndcg=dcg(grades)/dcg(sorted(w.values(),reverse=True)[:10]),
        hit1_n=int(first==1),hit10_n=int(first>0),required1_n=int(grades[:1]==[2]),
        required10_n=int(2 in grades),all_groups_n=mapped(q,ids),
        all_required_ids_n=int({r for r,g in w.items() if g==2}<=set(ids)),all_positive_n=int(set(w)<=set(ids)))
def aggregate(rows):
    return {k:sum(x[k] for x in rows) if k.endswith('_n') else round(statistics.mean(x[k] for x in rows),8) for k in metrics(next(iter(queries)),[])}
def score(rows,selected=None):
    selected=selected or modes
    data={};details=[]
    for row in rows:
        q=row['query_id'];m=row['mode'];key=(q,m)
        check(q in queries and m in selected and key not in data,('Unknown/duplicate',key))
        check(row['http_status']==200 and not row.get('error'),('HTTP error',key))
        payload=row['request_payload'];a=row['response_raw']
        check(payload['query']==queries[q]==a['query'] and a['requested_mode']==m==a['executed_mode']==payload['mode'],('Query/mode',key))
        check(a['snapshot']=='2025-01-01' and not a.get('law_id') and not a.get('record_type') and payload['top_k']==10 and not a.get('fallback_used'),('Scope',key))
        ids=[x['record_id'] for x in a['results']]
        check(len(ids)==len(set(ids))==10,('Top-10',key))
        for rank,x in enumerate(a['results'],1):
            check(x['rank']==rank and catalog[x['record_id']]==[x['content_sha256'],x['payload_sha256']],('Record mismatch',key))
        card=(a.get('answer') or {}).get('excerpts') or []
        refs={x['record_id'] for x in card if x.get('record_id')}
        data[key]=dict(qid=q,mode=m,**metrics(q,ids),positive=len(qrels[q]),card_status=a.get('answer_status',''),
            card_groups_exact_id=mapped(q,refs),card_zero_ids='|'.join(sorted(r for r in refs if judged[q].get(r)==0)),
            elapsed_ms=row['elapsed_ms'],top10='|'.join(ids),question=queries[q])
    check(len(data)==54*len(selected),'Incomplete log')
    summary=[]
    for m in selected:
        subset=[data[q,m] for q in queries];details.extend(subset)
        times=sorted(x['elapsed_ms'] for x in subset)
        summary.append(dict(mode=m,n=54,**aggregate(subset),p50_ms=times[26],p95_ms=times[51],
          cards_all_groups_exact_id=sum(x['card_groups_exact_id'] for x in subset),cards_with_grade0=sum(bool(x['card_zero_ids']) for x in subset)))
    return summary,details
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('live',type=Path);p.add_argument('out',type=Path);p.add_argument('--rerank-only',action='store_true')
    args=p.parse_args()
    data=args.live.read_bytes()
    s,d=score([json.loads(x) for x in data.decode('utf-8-sig').splitlines() if x.strip()],modes[-1:] if args.rerank_only else modes)
    out=args.out;out.mkdir(parents=True,exist_ok=False)
    save(out/'benchmark.csv',s);save(out/'per-query.csv',d)
    (out/'input_sha256.txt').write_text('log '+digest(data)+'\nqrels '+load('audit/inputs.json')['qrels']+'\n',encoding='utf-8')
    print(json.dumps(s,indent=2))
if __name__=='__main__':main()
