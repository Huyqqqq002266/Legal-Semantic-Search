"""Verify the pinned packages and start the v6 demo on a loopback port."""

import argparse
import errno
import json
import os
from pathlib import Path
import socket
import struct
import sys
from threading import Thread
from time import monotonic, sleep
from urllib.request import urlopen
import webbrowser

from .backend import DEMO_BUILD, DemoError, PINS, checked_archive

ROOT = Path(__file__).resolve().parent.parent
LAUNCH_STATE = ROOT / "staging/v6-demo-launch"


def live_profile(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/healthz", timeout=.7) as response:
            data = json.load(response)
        if (data.get("demo_build") == DEMO_BUILD
                and all(data.get(key) == PINS[key] for key in ("dataset_version", "index_version"))):
            return data.get("profile")
    except (OSError, ValueError):
        pass
    return None


def reusable(port, profile):
    if live_profile(port) != profile:
        return False
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/status", timeout=.7) as response:
            modes = json.load(response)["modes"]
        requested = ("bm25", "dense", "hybrid", "hybrid_rerank") if profile == "full" else ("bm25",)
        return all(modes[mode]["phase"] not in {"error", "disabled"} for mode in requested)
    except (OSError, ValueError, KeyError):
        return False


def remembered_port(profile):
    try:
        return int((LAUNCH_STATE / f"{profile}.txt").read_text(encoding="ascii"))
    except (OSError, ValueError):
        return None


def open_tab(port, profile):
    url = f"http://127.0.0.1:{port}/?mode={'hybrid' if profile == 'full' else 'bm25'}"
    if not webbrowser.open(url):
        print(f"Không gọi được trình duyệt mặc định. Mở {url}", flush=True)


def open_when_ready(port, profile):
    end = monotonic() + 20
    while monotonic() < end:
        if live_profile(port) == profile:
            open_tab(port, profile)
            return
        sleep(.2)
    print("Chưa mở được trình duyệt. Mở URL đã in khi server sẵn sàng.", flush=True)


def package_path(kind):
    setting = f"VTLS_{kind.upper()}_ZIP"
    name = PINS[kind + "_zip"]
    hint = os.environ.get(setting)
    shared = Path(os.environ.get("VTLS_ASSET_ROOT", ROOT))
    directories = (ROOT, ROOT / "staging", ROOT / "artifacts", shared / "staging",
                   shared / "artifacts", shared / "staging/huy-hybrid-v6-001/worktree/artifacts")
    candidates = [Path(hint)] if hint else [directory / name for directory in directories]
    path = next((candidate for candidate in candidates if candidate.is_file()), candidates[0]).resolve()
    os.environ[setting] = str(path)
    if kind == "hybrid" and not path.is_file():
        print(f"Thiếu {name}. Chế độ BM25 vẫn mở, các chế độ model báo thiếu gói.", file=sys.stderr, flush=True)
        return
    with checked_archive(path, kind):
        print(f"SHA-256 {name}: {PINS[kind + '_zip_sha256']} — {path}", flush=True)


def reserve_port(preferred):
    sock = socket.socket()
    try:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            sock.bind(("127.0.0.1", preferred))
        except OSError as exc:
            if exc.errno not in {errno.EADDRINUSE, 10048, 10013}:
                raise
            sock.bind(("127.0.0.1", 0))
        return sock
    except BaseException:
        sock.close()
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8502, help="Preferred port. Use 0 for any free port.")
    parser.add_argument("--profile", choices=("full", "bm25"), default="full")
    parser.add_argument("--preload", action=argparse.BooleanOptionalAction, default=True,
                        help="Preload the modes for this profile.")
    parser.add_argument("--preload-reranker", action="store_true", help="Preload the CPU-heavy cross-encoder too.")
    parser.add_argument("--open-browser", action="store_true", help="Open or reuse the matching local demo.")
    args = parser.parse_args()
    if sys.version_info[:2] != (3, 11) or struct.calcsize("P") != 8 or sys.prefix == sys.base_prefix:
        parser.exit(2, "Cần chạy bằng Python 3.11 64-bit trong venv của dự án.\n")
    for kind in (("bm25", "hybrid") if args.profile == "full" else ("bm25",)):
        try:
            package_path(kind)
        except (DemoError, OSError) as exc:
            print(f"Gói {kind} chưa khả dụng. Giao diện vẫn mở để báo lỗi theo chế độ: {exc}",
                  file=sys.stderr, flush=True)
    os.environ.setdefault("VTLS_VECTOR_BACKEND", "local")
    os.environ["VTLS_PROFILE"] = args.profile
    os.environ["VTLS_ENABLE_RERANK"] = "1" if args.profile == "full" else "0"
    os.environ["VTLS_PRELOAD"] = "1" if args.preload or args.open_browser else "0"
    os.environ["VTLS_PRELOAD_RERANK"] = "1" if args.preload_reranker else "0"
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("OMP_NUM_THREADS", "4")
    os.environ.setdefault("MKL_NUM_THREADS", "4")
    shared = Path(os.environ.get("VTLS_ASSET_ROOT", ROOT))
    cache = shared / "staging/huy-hybrid-v6-qa-001/model-cache"
    if cache.is_dir():
        os.environ.setdefault("HF_HOME", str(cache))
    reranker = (shared / "staging/qdrant-general-ranking-001/hf-reranker/hub/"
                "models--BAAI--bge-reranker-v2-m3/snapshots" / PINS["reranker_revision"])
    if reranker.is_dir():
        os.environ.setdefault("VTLS_RERANKER_SNAPSHOT", str(reranker))

    if args.port and reusable(args.port, args.profile):
        print(f"Demo v6 URL: http://127.0.0.1:{args.port}/ (đang chạy)", flush=True)
        if args.open_browser:
            open_tab(args.port, args.profile)
        return

    import uvicorn

    with reserve_port(args.port) as sock:
        port = sock.getsockname()[1]
        if args.port and port != args.port:
            previous = remembered_port(args.profile)
            if previous and previous != args.port and reusable(previous, args.profile):
                print(f"Cổng {args.port} đang được dùng hoặc không bind được. "
                      f"Dùng lại demo ở cổng {previous}.", flush=True)
                print(f"Demo v6 URL: http://127.0.0.1:{previous}/ (đang chạy)", flush=True)
                if args.open_browser:
                    open_tab(previous, args.profile)
                return
            print(f"Cổng {args.port} đang được dùng hoặc không bind được. Demo dùng cổng {port}.", flush=True)
        LAUNCH_STATE.mkdir(parents=True, exist_ok=True)
        (LAUNCH_STATE / f"{args.profile}.txt").write_text(str(port), encoding="ascii")
        print(f"Demo v6 URL: http://127.0.0.1:{port}/", flush=True)
        if args.open_browser:
            Thread(target=open_when_ready, args=(port, args.profile), daemon=True).start()
        config = uvicorn.Config("v6_demo.api:app", host="127.0.0.1", port=port)
        uvicorn.Server(config).run(sockets=[sock])


if __name__ == "__main__":
    main()
