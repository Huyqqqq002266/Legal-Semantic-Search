"""Local demo. Delegate the full retrieval path and proof validation to the frozen B2 copy."""
import argparse
import socket
from threading import Thread
from time import perf_counter
from typing import Literal
from html import escape
import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware
import demo
from compose import complete, expand
from evidence import read
from contextvars import ContextVar
from functools import wraps
from threading import Lock

stage_times = ContextVar("stage_times", default=None)
vector_memo = ContextVar('vector_memo',default=None)
instrument_lock = Lock()


def instrument():
    hf = demo.vectors.hf
    with instrument_lock:
        if getattr(hf,"_instrumented",False):
            return
        for name,label in [("encode_query_dense","encode_ms"),
                           ("search_hybrid_rrf","candidate_total_ms"),
                           ("rerank_rrf_candidates","rerank_ms")]:
            original = getattr(hf,name)
            def wrapper(*args,_fn=original,_label=label,**kwargs):
                memo=vector_memo.get()
                key=(id(args[0].get('model')),args[1],kwargs.get('max_length',512)) if _label=='encode_ms' and memo is not None else None
                if key is not None and key in memo:
                    return memo[key].copy()
                start=perf_counter()
                try:
                    value=_fn(*args,**kwargs)
                    if key is not None:memo[key]=value.copy()
                    return value
                finally:
                    times=stage_times.get()
                    if times is not None:
                        times[_label]=times.get(_label,0)+1000*(perf_counter()-start)
            setattr(hf,name,wrapper)
        hf._instrumented=True

HERE = demo.HERE
app = FastAPI()
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
reverse = demo.bench.load(HERE / "sanction-carriers.json")
if reverse["dataset"] != demo.bench.sha(demo.V9 / "dataset/candidate_manifest.json"):
    raise ValueError("Sai binding hồ sơ dẫn chiếu")


class Search(demo.Request):
    answer_profile: Literal["legacy", "grounded"] = "grounded"
    facet_retrieval: bool | None = None
    answer_enrichment: bool = True


@app.get("/api/status")
def status():
    return {**demo.status(), "demo_build":"v9-grounded-answer.2","answer_profile":"grounded"}


@app.get("/assets/app.js")
def frontend():
    return FileResponse(HERE / "candidate.js", media_type="text/javascript", headers={"Cache-Control":"no-store"})


@app.get("/assets/display-data.json")
def display():
    metrics = HERE / "display.json"
    return {"dataset":demo.catalog,"evaluation":demo.bench.load(metrics) if metrics.exists() else None}


@app.post("/api/search")
def search(payload: Search):
    start = perf_counter()
    demo.ensure(payload.mode)
    if payload.mode!="bm25":
        instrument()
    times={}
    stage_times.set(times)
    vector_memo.set({})
    extended = payload.evidence_rerank if payload.facet_retrieval is None else payload.facet_retrieval
    if extended and not payload.evidence_rerank:
        raise HTTPException(422,"Tra bổ sung chỉ áp dụng với cấu hình thử của Reranker.")
    query = payload.query.strip()
    base = demo.search(demo.Request(**payload.model_dump(exclude={"answer_profile","facet_retrieval","include_answer","answer_enrichment"}),
                                    include_answer=payload.include_answer and payload.answer_profile=="legacy"))
    hits = base["results"]
    extra = expand(query,hits,base["rerank_trace"],demo.active.mapping,reverse["carriers"],
                   law=payload.law_id) if extended else []
    enrichment_calls=[]
    if payload.answer_enrichment and payload.include_answer and payload.answer_profile=='grounded':
        from enrichment import collect
        added,enrichment_calls=collect(query,hits,payload.mode,payload.law_id,demo.active,demo.vectors,base['rerank_trace'],reverse['carriers'])
        seen={h['record_id'] for h in extra}
        extra.extend(h for h in added if h['record_id'] not in seen)
    if payload.include_answer and payload.answer_profile == "grounded":
        def timed_read(rid):
            started=perf_counter()
            try:
                return read(rid)
            finally:
                times["source_read_ms"]=times.get("source_read_ms",0)+1000*(perf_counter()-started)
        assembled=perf_counter()
        answer = complete(query,hits,extra,timed_read)
        times["assembly_total_ms"]=1000*(perf_counter()-assembled)
        base.update(answer=answer,answer_status=answer["status"])
    times["candidate_without_encode_ms"]=max(0,times.get("candidate_total_ms",0)-times.get("encode_ms",0))
    times["assembly_without_source_ms"]=max(0,times.get("assembly_total_ms",0)-times.get("source_read_ms",0))
    return {**base, "requested_mode":payload.mode, "answer_profile":payload.answer_profile,"evidence_pool":extra,
            "facet_retrieval":extended, "answer_enrichment":payload.answer_enrichment,'enrichment_calls':enrichment_calls,
            "server_ms":1000*(perf_counter()-start),"timings":times}


@app.get("/sources/{record_id}/{i}",response_class=HTMLResponse)
def source(record_id:str,i:int):
    response = demo.source(record_id,i)
    path = demo.active.mapping[record_id]["citation_path"]
    for unit in read(record_id):
        if any(x["href"] == f"/sources/{record_id}/{i}" for x in unit["body"]):
            return response.replace(f"<p>{escape(path)}</p>", f"<p>{escape(unit['path'])}</p>", 1)
    return response


app.mount("/",demo.app)


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8525)
    port=parser.parse_args().port
    if port in {8515,8520,8522,8523,8524} or not 1024 <= port <= 65535:
        parser.error("Cần cổng thử riêng.")
    with socket.socket() as sock:
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        sock.bind(("127.0.0.1",port))
        sock.listen()
        print(f"http://127.0.0.1:{port}/",flush=True)
        Thread(target=demo.initialize,daemon=True).start()
        uvicorn.Server(uvicorn.Config(app,host="127.0.0.1",port=port)).run(sockets=[sock])
