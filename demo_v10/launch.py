"""Launcher for VTLS Demo v10 (port 8536, v10-candidate.5-simple, isolated .runtime/v105-simple/hf-home)."""
import argparse
import os
import runpy
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parent


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=8536)
    cli.add_argument("--bundle-dir", type=Path, help="Đường dẫn thư mục gói corpus .4 hoặc file ZIP")
    cli.add_argument("--model-cache", type=Path, help="Thư mục cache HF cho BGE-M3 và Reranker")
    cli.add_argument("--hf-hub-cache", type=Path, help="Đường dẫn HF_HUB_CACHE")
    cli.add_argument("--reranker-snapshot", type=Path, help="Đường dẫn snapshot reranker cục bộ")
    cli.add_argument("--no-browser", action="store_true")
    cli.add_argument("--fixture-dir", type=Path, help=argparse.SUPPRESS)
    cli.add_argument("--serve-direct", action="store_true", help=argparse.SUPPRESS)
    args = cli.parse_args()

    if args.port in {8515, 8524, 8525, 8526, 8529, 8530, 8531, 8532, 8533, 8534, 8535} or not 1024 <= args.port <= 65535:
        cli.error("Cần chọn cổng thử riêng trong khoảng 1024-65535 (tránh 8515, 8524-8526, 8529-8535).")
    explicit_bundle = args.bundle_dir or os.environ.get("VTLS_V10_BUNDLE_DIR")
    if explicit_bundle is not None and not Path(explicit_bundle).exists():
        cli.error(f"Không tìm thấy bundle v10 đã chỉ định: {explicit_bundle}")
    from verify import verify_source

    try:
        verify_source()
    except (OSError, ValueError) as exc:
        cli.error(f"Kiểm tra mã nguồn demo v10 thất bại: {exc}")

    os.environ["PYTHONDONTWRITEBYTECODE"] = "1"
    state = Path(os.environ.get("VTLS_STATE_DIR", str(REPO_ROOT / ".runtime/v105/state"))).resolve()
    if state.is_relative_to(ROOT):
        cli.error("VTLS_STATE_DIR phải nằm ngoài thư mục mã nguồn demo_v10.")
    state.mkdir(parents=True, exist_ok=True)
    hf_home = (state / "hf-home").resolve()
    hf_home.mkdir(parents=True, exist_ok=True)

    os.environ["VTLS_STATE_DIR"] = str(state)
    os.environ["VTLS_V10_ROOT"] = str(ROOT)
    os.environ["HF_HOME"] = str(hf_home)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
    for key in ("HF_TOKEN", "HUGGING_FACE_HUB_TOKEN"):
        os.environ.pop(key, None)

    if args.bundle_dir:
        os.environ["VTLS_V10_BUNDLE_DIR"] = str(args.bundle_dir.resolve())
    if args.model_cache:
        os.environ["VTLS_MODEL_CACHE"] = str(args.model_cache.resolve())
    if args.hf_hub_cache:
        os.environ["HF_HUB_CACHE"] = str(args.hf_hub_cache.resolve())
    if args.reranker_snapshot:
        os.environ["VTLS_RERANKER_SNAPSHOT"] = str(args.reranker_snapshot.resolve())

    if args.hf_hub_cache and not args.model_cache:
        os.environ.pop("VTLS_MODEL_CACHE", None)
    os.environ.setdefault("VTLS_EVAL_DIR", str(REPO_ROOT / "evaluation/v105/display"))
    for key, value in {
        "VTLS_RERANK_POOL": "10", "VTLS_CARD_POOL_DEPTH": "60", "VTLS_LEGAL_MATCH": "1",
        "VTLS_RESERVE_FILTER": "1", "VTLS_HYBRID_DEMOTE": "1", "VTLS_SEARCH_TIMEOUT_S": "90",
    }.items():
        os.environ[key] = value

    if args.serve_direct:
        os.environ["VTLS_AUDIT_RUNTIME"] = "1"
        if str(ROOT) not in sys.path:
            sys.path.insert(0, str(ROOT))
        os.environ["PYTHONPATH"] = str(ROOT)
        import importlib
        import sitecustomize
        if not getattr(sitecustomize, "INSTALLED", False):
            importlib.reload(sitecustomize)
        app_py = ROOT / "app.py"
        sys.argv = [str(app_py), "--port", str(args.port)]
        if args.fixture_dir:
            sys.argv.extend(["--fixture-dir", str(args.fixture_dir.resolve())])
        runpy.run_path(str(app_py), run_name="__main__")
        return 0

    with socket.socket() as check:
        try:
            check.bind(("127.0.0.1", args.port))
        except OSError:
            cli.error(f"Cổng {args.port} đang được sử dụng; hãy dùng cổng khác với --port.")

    if not args.fixture_dir:
        from importlib.util import find_spec
        from bundle_loader import resolve_bundle_dir, resolve_model_caches, local_cache_root

        missing = [k for k in ("fastapi", "uvicorn", "numpy", "scipy", "bm25s") if not find_spec(k)]
        if missing:
            cli.error("Thiếu " + ", ".join(missing) + ". Xem docs/RUNNING_DEMO.md để cài thư viện.")
        try:
            bundle = resolve_bundle_dir(args.bundle_dir)
        except (OSError, ValueError) as exc:
            cli.error(f"{exc} Chạy scripts/prepare_v105.py --from-dir THU_MUC_DU_LIEU.")
        os.environ["VTLS_V10_BUNDLE_DIR"] = str(bundle)
        os.environ.setdefault("HF_HUB_CACHE", str(local_cache_root()))
        validation = subprocess.run([sys.executable, "-X", "utf8", "-B", str(ROOT / "verify.py"),
                                     "--bundle-dir", str(bundle)])
        if validation.returncode:
            cli.error("Gói corpus, BM25 hoặc Dense không hợp lệ. Kiểm tra bộ .4 bằng scripts/prepare_v105.py.")
        if not (bundle / "dense/dense_manifest.json").is_file():
            print("Thiếu Dense. Cần đủ ba thư mục dataset, bm25, dense. Xem docs/RUNNING_DEMO.md.", flush=True)
        caches = resolve_model_caches(bundle)
        for key in ("dense_snapshot", "reranker_snapshot"):
            if not caches[key]:
                print(f"Thiếu {key}. Kiểm tra VTLS_MODEL_CACHE hoặc chạy scripts/setup_v10_models.py.", flush=True)
        if not all(find_spec(k) for k in ("torch", "transformers")):
            print("Thiếu thư viện model. Xem docs/RUNNING_DEMO.md, các chế độ liên quan sẽ không khả dụng.", flush=True)

    command = [
        sys.executable,
        "-X",
        "utf8",
        "-B",
        str(Path(__file__).resolve()),
        "--serve-direct",
        "--port",
        str(args.port),
    ]
    if args.fixture_dir:
        command.extend(["--fixture-dir", str(args.fixture_dir.resolve())])

    url = f"http://127.0.0.1:{args.port}/"
    print(
        f"Demo v10 (v10-candidate.5-simple | 2.830 bản ghi | Snapshot 2025-01-01): {url}\n"
        f"State/HF_HOME: {state}",
        flush=True,
    )
    process = subprocess.Popen(command)
    if not args.no_browser:
        def open_when_serving():
            for _ in range(120):
                if process.poll() is not None:
                    return
                try:
                    with urlopen(url, timeout=1) as response:
                        if response.status == 200:
                            webbrowser.open(url)
                            return
                except (URLError, OSError):
                    time.sleep(0.5)

        threading.Thread(target=open_when_serving, daemon=True).start()
    try:
        return process.wait()
    except KeyboardInterrupt:
        process.terminate()
        try:
            return process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            return process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
