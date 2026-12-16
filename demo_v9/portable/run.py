"""Portable path/cache adapter outside the unchanged repo snapshot."""
import os,sys,json,argparse,runpy,threading,time
from pathlib import Path
from prepare import prepare
ROOT=Path(__file__).resolve().parent.parent
def main():
    parser=argparse.ArgumentParser();parser.add_argument('--port',type=int,default=8530)
    parser.add_argument('--hf-home',type=Path);parser.add_argument('--reranker-snapshot',type=Path)
    args=parser.parse_args();prepare()
    state=Path(os.environ.get('VTLS_STATE_DIR',str(ROOT.parent/(ROOT.name+' runtime')))).resolve();state.mkdir(parents=True,exist_ok=True)
    os.environ['VTLS_STATE_DIR']=str(state);os.environ['VTLS_PACKET_ROOT']=str(ROOT);os.environ['VTLS_AUDIT_RUNTIME']='1'
    os.environ['HF_HOME']=str((args.hf_home or Path(os.environ.get('HF_HOME',str(state/'model-cache')))).resolve())
    revision='953dc6f6f85a1b2dbfca4c34a2796e7dde08d41e'
    snap=(args.reranker_snapshot or Path(os.environ.get('VTLS_RERANKER_SNAPSHOT',str(state/'reranker'/revision)))).resolve()
    os.environ['VTLS_RERANKER_SNAPSHOT']=str(snap)
    os.environ.setdefault('VTLS_RERANKER_CACHE_ROOT',str(snap.parent))
    for key in ['HF_TOKEN','HUGGING_FACE_HUB_TOKEN']:os.environ.pop(key,None)
    for key in ['HF_HUB_OFFLINE','TRANSFORMERS_OFFLINE','HF_HUB_DISABLE_TELEMETRY','HF_HUB_DISABLE_IMPLICIT_TOKEN']:os.environ[key]='1'
    # Only the new portable directory, never the original workspace.
    os.environ['PYTHONPATH']=str(ROOT/'portable');sys.path.insert(0,str(ROOT/'portable'))
    standards=[Path(sys.prefix).resolve(),Path(sys.base_prefix).resolve()]
    sys.path[:]=[str(ROOT/'portable')]+[p for p in sys.path if p and any(Path(p).resolve().is_relative_to(s) for s in standards)]
    import sitecustomize,importlib
    if not getattr(sitecustomize,'INSTALLED',False):importlib.reload(sitecustomize)
    if not sitecustomize.INSTALLED:raise ValueError('Audit was not enabled')
    repo=ROOT/'repo';app=repo/'staging/project2-structured-candidate-001/app.py'
    os.chdir(repo);sys.path.insert(0,str(app.parent));sys.argv=[str(app),'--port',str(args.port)]
    (state/'server.json').write_text(json.dumps(dict(pid=os.getpid(),port=args.port,packet_root=str(ROOT),python=sys.executable,repo=str(repo)),indent=2),'utf8')
    def trace():
        while True:
            time.sleep(4)
            rows={n:str(Path(m.__file__).resolve()) for n,m in list(sys.modules.items()) if getattr(m,'__file__',None) and Path(m.__file__).is_file()}
            (state/f'modules-{os.getpid()}.json').write_text(json.dumps(dict(modules=rows,sys_path=sys.path,cwd=os.getcwd()),indent=2),'utf8')
    threading.Thread(target=trace,daemon=True).start()
    print(f'Baseline8529 copy: http://127.0.0.1:{args.port}/ ; state={state}',flush=True)
    runpy.run_path(str(app),run_name='__main__')
if __name__=='__main__':main()
