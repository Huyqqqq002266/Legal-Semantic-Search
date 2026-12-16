"""Worker adapter for the pinned v9 consumer and existing answer pipeline."""
import json,os,time
from pathlib import Path
from fastapi import HTTPException
from deadline_workers import DemoError

HERE=Path(__file__).resolve().parent
PINNED=json.loads((HERE/"data_config.json").read_text("utf8"))['catalog']
def initial():
    return {**PINNED,"demo_build":"project2-structured-candidate.1","binding_origin":"pinned_expected; workers validate before ready",
            "modes":{m:dict(phase="loading",message="Đang kiểm hash và nạp worker v9.") for m in PINNED["modes"]}}

class Service:
    def ensure(self,mode):
        import demo
        if demo.active is None:
            demo.initialize(load_models=mode!="bm25")
        demo.ensure(mode)
    def status(self):
        import demo
        return {**initial(),**demo.status()} if demo.active else initial()
    def search(self,mode,payload):
        self.ensure(mode)
        import candidate
        try:
            return candidate.search(candidate.Search(**payload))
        except HTTPException as exc:
            return {"_http_error":dict(status=exc.status_code,detail=exc.detail)}
    def detail(self,operation,rid,index=None):
        self.ensure("bm25")
        import demo,candidate
        if operation=="record":
            return demo.read_record(rid)
        if operation=="source":
            return candidate.source(rid,index)
        if operation=="original":
            locator,quote,path=demo.resolve_proof(rid,index)
            return dict(path=str(path),format=locator.get("format",""),law=demo.active.mapping[rid]["law_id"])
        raise KeyError(operation)

class FixtureService:
    """Synthetic operation for testing the actual production deadline transport."""
    def ensure(self,mode):
        pass
    def status(self):
        return {**initial(),"modes":{m:dict(phase="ready") for m in initial()["modes"]},
                "fixture":True}
    def search(self,mode,payload):
        folder=Path(os.environ["VTLS_TC11_DIR"])
        if payload["query"]=="__tc11_slow__":
            (folder/"victim.pid").write_text(str(os.getpid()))
            time.sleep(40)
            (folder/"completed").write_text("unexpected completion")
        return dict(fixture=True,pid=os.getpid(),executed_mode=mode,results=[],answer=None,state="no_hits")
    def detail(self,*args):
        return {}
