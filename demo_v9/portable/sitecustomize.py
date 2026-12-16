"""Read audit inherited by every worker. No retrieval or source code is patched."""
import sys,os,json,threading
from pathlib import Path
INSTALLED=False
if os.environ.get('VTLS_AUDIT_RUNTIME')=='1':
    _root=Path(os.environ['VTLS_PACKET_ROOT']).resolve()
    _state=Path(os.environ['VTLS_STATE_DIR']).resolve();_state.mkdir(parents=True,exist_ok=True)
    _old=Path(os.environ['VTLS_FORBIDDEN_ROOT']).resolve() if os.environ.get('VTLS_FORBIDDEN_ROOT') else None
    _allow=[_root,_state,Path(sys.prefix).resolve(),Path(sys.base_prefix).resolve()]
    for _key in ['HF_HOME','VTLS_RERANKER_CACHE_ROOT']:
        if os.environ.get(_key):_allow.append(Path(os.environ[_key]).resolve())
    _local=threading.local();_seen=set()
    def _within(p,r):return p==r or p.is_relative_to(r)
    def _emit(value):
        with (_state/f'audit-{os.getpid()}.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(value,ensure_ascii=False)+'\n')
    def _audit(event,args):
        if getattr(_local,'busy',False) or event not in {'open','os.listdir','os.scandir'} or not args or not isinstance(args[0],(str,bytes,os.PathLike)):return
        _local.busy=True
        try:
            p=Path(os.fsdecode(args[0])).resolve()
            if event=='open':
                mode=args[1] if len(args)>1 else None;flags=args[2] if len(args)>2 else 0
                writing=(isinstance(mode,str) and any(x in mode for x in 'wax+')) or (isinstance(flags,int) and bool(flags & (os.O_WRONLY|os.O_RDWR|os.O_CREAT|os.O_TRUNC|os.O_APPEND)))
                cache_roots=[Path(os.environ[k]).resolve() for k in ['HF_HOME','VTLS_RERANKER_CACHE_ROOT'] if os.environ.get(k)]
                if writing and (_within(p,_root) or any(_within(p,r) for r in cache_roots)):
                    _emit(dict(event='BLOCKED_WRITE',path=str(p),pid=os.getpid()));raise PermissionError('Read-only packet/cache during runtime')
            if p.name.casefold() in {'.env','credentials','id_rsa','token'}:raise PermissionError('Secret-like file is outside baseline runtime')
            bad_eval=_within(p,_root/'evaluation')
            bad_old=_old and _within(p,_old) and not any(_within(p,r) for r in _allow)
            if bad_eval or bad_old:
                _emit(dict(event='BLOCKED',operation=event,path=str(p),pid=os.getpid()))
                raise PermissionError('Baseline isolation blocked a non-runtime path')
            key=(event,str(p))
            if key not in _seen:
                _seen.add(key);_emit(dict(event=event,path=str(p),pid=os.getpid()))
        finally:_local.busy=False
    _local.busy=True
    try:_emit(dict(event='AUDIT_INSTALLED',pid=os.getpid(),packet_root=str(_root),old_root=str(_old),shared_environment=str(sys.prefix),allowed_roots=[str(x) for x in _allow]))
    finally:_local.busy=False
    sys.addaudithook(_audit)
    INSTALLED=True
    def _trace_modules():
        import time
        while True:
            time.sleep(10)
            rows={n:str(Path(m.__file__).resolve()) for n,m in list(sys.modules.items()) if getattr(m,'__file__',None) and Path(m.__file__).is_file()}
            (_state/f'modules-{os.getpid()}.json').write_text(json.dumps(dict(modules=rows,sys_path=sys.path,cwd=os.getcwd()),indent=2),'utf8')
    threading.Thread(target=_trace_modules,daemon=True).start()
