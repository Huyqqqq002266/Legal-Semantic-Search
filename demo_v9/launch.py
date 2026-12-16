"""Run the tracked 8529 source with explicit artifacts, offline model caches and state."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

ROOT = Path(__file__).resolve().parent


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--port', type=int, default=8530)
    cli.add_argument('--baseline-zip', type=Path)
    cli.add_argument('--artifacts-dir', type=Path)
    cli.add_argument('--hf-home', type=Path)
    cli.add_argument('--reranker-snapshot', type=Path)
    cli.add_argument('--prepare-only', action='store_true')
    cli.add_argument('--no-browser', action='store_true')
    cli.add_argument('--fixture-dir', type=Path, help=argparse.SUPPRESS)
    args = cli.parse_args()
    if args.port in {8515, 8524, 8525, 8526} or not 1024 <= args.port <= 65535:
        cli.error('Use a free demo port from 1024 to 65535; historical baseline ports stay protected.')
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    state = Path(os.environ.get('VTLS_STATE_DIR', str(ROOT.parent / '.runtime/v9'))).resolve()
    if state.is_relative_to(ROOT):
        cli.error('Runtime state must be outside read-only demo_v9 source.')
    state.mkdir(parents=True, exist_ok=True)
    os.environ['VTLS_STATE_DIR'] = str(state)
    for value, key in [(args.baseline_zip, 'VTLS_V9_BASELINE_ZIP'),
                       (args.artifacts_dir, 'VTLS_V9_ARTIFACTS')]:
        if value:
            os.environ[key] = str(value.resolve())
    if args.fixture_dir:
        # Explicit synthetic transport check; never advertised as a real model run.
        app = ROOT / 'repo/staging/project2-structured-candidate-001/app.py'
        return subprocess.call([sys.executable, '-B', str(app), '--port', str(args.port),
                                '--fixture-dir', str(args.fixture_dir.resolve())])
    sys.path.insert(0, str(ROOT / 'portable'))
    from prepare import prepare
    bundle = prepare()
    if args.prepare_only:
        print(json.dumps({'prepared': str(bundle), 'targets': 2374}, ensure_ascii=False))
        return 0
    # Check occupancy without killing another user's process or silently changing port.
    with socket.socket() as check:
        try:
            check.bind(('127.0.0.1', args.port))
        except OSError:
            cli.error(f'Port {args.port} is occupied; reuse the existing demo or pass --port with a free port.')
    command = [sys.executable, '-B', str(ROOT / 'portable/run.py'), '--port', str(args.port)]
    for name, value in [('--hf-home', args.hf_home), ('--reranker-snapshot', args.reranker_snapshot)]:
        if value:
            command.extend([name, str(value.resolve())])
    url = f'http://127.0.0.1:{args.port}/'
    print('Demo v9: ' + url + '\nWait for each mode to report ready; missing models never fall back to BM25.', flush=True)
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
                    time.sleep(.5)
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


if __name__ == '__main__':
    raise SystemExit(main())
