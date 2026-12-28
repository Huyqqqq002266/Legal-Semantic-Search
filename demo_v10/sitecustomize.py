"""Runtime read-only audit hook for demo_v10 with HF_HOME isolated under .runtime/v10/hf-home."""
import json
import os
import sys
import threading
from pathlib import Path

INSTALLED = False

if os.environ.get("VTLS_AUDIT_RUNTIME") == "1":
    _root = Path(os.environ["VTLS_V10_ROOT"]).resolve()
    _state = Path(os.environ["VTLS_STATE_DIR"]).resolve()
    _state.mkdir(parents=True, exist_ok=True)
    _hf_home = Path(os.environ["HF_HOME"]).resolve()
    _hf_home.mkdir(parents=True, exist_ok=True)

    _read_only_roots = [_root]
    for _key in ("VTLS_EVAL_DIR", "VTLS_V10_BUNDLE_DIR", "VTLS_MODEL_CACHE", "HF_HUB_CACHE", "VTLS_RERANKER_SNAPSHOT"):
        if os.environ.get(_key):
            _read_only_roots.append(Path(os.environ[_key]).resolve())

    _allow_write = [_state, _hf_home]
    _allow_read = [*_read_only_roots, *_allow_write, Path(sys.prefix).resolve(), Path(sys.base_prefix).resolve()]
    _local = threading.local()

    def _within(p: Path, r: Path) -> bool:
        return p == r or p.is_relative_to(r)

    def _emit(value: dict):
        with (_state / f"audit-{os.getpid()}.jsonl").open("a", encoding="utf8") as f:
            f.write(json.dumps(value, ensure_ascii=False) + "\n")

    def _audit(event, args):
        if (
            getattr(_local, "busy", False)
            or event not in {"open", "os.listdir", "os.scandir"}
            or not args
            or not isinstance(args[0], (str, bytes, os.PathLike))
        ):
            return
        _local.busy = True
        try:
            p = Path(os.fsdecode(args[0])).resolve()
            if event == "open":
                mode = args[1] if len(args) > 1 else None
                flags = args[2] if len(args) > 2 else 0
                writing = (isinstance(mode, str) and any(x in mode for x in "wax+")) or (
                    isinstance(flags, int) and bool(flags & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND))
                )
                if writing and not any(_within(p, w) for w in _allow_write):
                    if any(_within(p, r) for r in _read_only_roots):
                        _emit({"event": "BLOCKED_WRITE", "path": str(p), "pid": os.getpid()})
                        raise PermissionError("Read-only demo_v10 source, bundle, or model cache during runtime")
            if p.name.casefold() in {".env", "credentials", "id_rsa", "token"}:
                raise PermissionError("Secret-like file is outside v10 runtime")
        finally:
            _local.busy = False

    _local.busy = True
    try:
        _emit({
            "event": "AUDIT_INSTALLED",
            "pid": os.getpid(),
            "v10_root": str(_root),
            "state_dir": str(_state),
            "hf_home": str(_hf_home),
            "allowed_roots": [str(x) for x in _allow_read],
        })
    finally:
        _local.busy = False
    sys.addaudithook(_audit)
    INSTALLED = True
