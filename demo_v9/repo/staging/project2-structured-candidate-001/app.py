"""Compatible API with isolated persistent BM25/model workers and a hard search deadline."""
import argparse,logging,os,socket,uuid
from pathlib import Path
from threading import Thread
from time import monotonic
from contextlib import asynccontextmanager
from fastapi import FastAPI,HTTPException,Request
from fastapi.responses import FileResponse,HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware
import uvicorn
from candidate import Search
from deadline_workers import Workers,DeadlineExceeded,WorkerError,DemoError
from service import Service,FixtureService

HERE=Path(__file__).resolve().parent
def create_app(factory=Service):
    workers=Workers(factory)
    def load(mode):
        lane=workers.lanes["bm25" if mode=="bm25" else "model"]
        try:
            workers.request(mode,"load",(mode,),monotonic()+600)
        except Exception as exc:
            logging.exception("Could not load %s",mode)
            lane.states={m:dict(phase="disabled",message=f"{type(exc).__name__}: {exc}") for m in lane.modes}
    @asynccontextmanager
    async def lifespan(app):
        Thread(target=load,args=("bm25",),daemon=True).start()
        Thread(target=load,args=("hybrid_rerank",),daemon=True).start()
        yield
        workers.close()
    app=FastAPI(lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware,allowed_hosts=["127.0.0.1","localhost"])
    @app.middleware("http")
    async def deadline(request,call_next):
        request.state.started=monotonic()
        return await call_next(request)
    @app.get("/")
    def home():
        return FileResponse(HERE/"web/index.html")
    @app.get("/assets/app.js")
    def javascript():
        return FileResponse(HERE/"candidate.js",media_type="text/javascript")
    @app.get("/assets/display-data.json")
    def display():
        return dict(dataset=workers.status(),evaluation=None)
    @app.get("/api/status")
    def status():
        pids={name:lane.process.pid if lane.process else None for name,lane in workers.lanes.items()}
        return {**workers.status(),"demo_build":"project2-structured-candidate.1","worker_pids":pids}
    @app.post("/api/search")
    def search(payload:Search,request:Request):
        mode=payload.mode
        if not payload.query.strip():
            raise HTTPException(422,"Thiếu câu hỏi.")
        if workers.status()["modes"][mode]["phase"]!="ready":
            raise HTTPException(503,dict(mode=mode,message="Backend đang nạp hoặc chưa khả dụng."))
        try:
            response=workers.request(mode,"search",(mode,payload.model_dump()),request.state.started+30)
        except DeadlineExceeded:
            Thread(target=load,args=(mode,),daemon=True).start()
            raise HTTPException(504,dict(mode=mode,code="SEARCH_TIMEOUT",
                                      message="Tra cứu vượt thời hạn30giây; worker đã dừng.",request_id=str(uuid.uuid4())))
        except (WorkerError,DemoError) as exc:
            raise HTTPException(503,dict(mode=mode,message=str(exc))) from exc
        if "_http_error" in response:
            error=response["_http_error"]
            raise HTTPException(error["status"],error["detail"])
        return response
    def detail(operation,rid,index=None):
        try:
            return workers.request("bm25","detail",(operation,rid,index),monotonic()+600)
        except KeyError:
            raise HTTPException(404,"Bản ghi không thuộc corpus v9.")
        except (WorkerError,DemoError,DeadlineExceeded) as exc:
            raise HTTPException(503,dict(mode="bm25",message=str(exc))) from exc
    @app.get("/api/records/{rid}")
    def record(rid:str):
        return detail("record",rid)
    @app.get("/sources/{rid}/{index}",response_class=HTMLResponse)
    def source(rid:str,index:int):
        return detail("source",rid,index)
    @app.get("/sources/{rid}/{index}/original")
    def original(rid:str,index:int):
        value=detail("original",rid,index)
        return FileResponse(value["path"],media_type="application/pdf" if value["format"]=="pdf" else "application/octet-stream",
                            filename=value["law"].replace("/","-")+"."+value["format"],
                            content_disposition_type="inline" if value["format"]=="pdf" else "attachment")
    app.mount("/assets",StaticFiles(directory=HERE/"web"),name="assets")
    return app

if __name__=="__main__":
    cli=argparse.ArgumentParser()
    cli.add_argument("--port",type=int,default=8529)
    cli.add_argument("--fixture-dir",type=Path)
    args=cli.parse_args()
    if args.port in {8515,8524,8525,8526} or not 1024<=args.port<=65535:
        cli.error("Cần cổng thử riêng.")
    if args.fixture_dir:
        args.fixture_dir.mkdir(parents=True,exist_ok=True)
        os.environ["VTLS_TC11_DIR"]=str(args.fixture_dir.resolve())
    with socket.socket() as listener:
        if hasattr(socket,"SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET,socket.SO_EXCLUSIVEADDRUSE,1)
        listener.bind(("127.0.0.1",args.port));listener.listen()
        print(f"http://127.0.0.1:{args.port}/",flush=True)
        uvicorn.Server(uvicorn.Config(create_app(FixtureService if args.fixture_dir else Service),
                                      host="127.0.0.1",port=args.port)).run(sockets=[listener])
