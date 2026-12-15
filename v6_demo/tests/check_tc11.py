"""Run TC-11 over real HTTP and prove the timed-out worker process exited."""

import argparse
import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import subprocess
import sys
from threading import Thread
from time import monotonic, sleep

from v6_demo.launch import reserve_port
from v6_demo.tests.live_http import request, save


def worker_alive(pid):
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        return True
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        if ctypes.get_last_error() == 87:
            return False
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        state = kernel.WaitForSingleObject(handle, 0)
        if state not in {0, 258}:
            raise ctypes.WinError(ctypes.get_last_error())
        return state == 258
    finally:
        kernel.CloseHandle(handle)


def fixture_server(out):
    import uvicorn
    from v6_demo.tests.fixture import app

    with reserve_port(0) as sock:
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app(), host="127.0.0.1", port=port))

        def wait_to_close():
            while not (out / "shutdown").exists():
                sleep(.15)
            server.should_exit = True

        Thread(target=wait_to_close, daemon=True).start()
        (out / "url.txt").write_text(f"http://127.0.0.1:{port}", encoding="ascii")
        server.run(sockets=[sock])


def checks(out):
    out.mkdir(parents=True)
    stdout = (out / "server.stdout.log").open("wb")
    stderr = (out / "server.stderr.log").open("wb")
    env = {**os.environ, "VTLS_TC11_FIXTURE": str(out), "VTLS_ENABLE_RERANK": "0"}
    with stdout, stderr, subprocess.Popen(
        [sys.executable, "-B", "-m", "v6_demo.tests.check_tc11", "--serve", "--out", str(out)],
        stdout=stdout, stderr=stderr, env=env,
    ) as process:
        try:
            until = monotonic() + 20
            while monotonic() < until:
                if (out / "url.txt").exists():
                    base = (out / "url.txt").read_text(encoding="ascii")
                    try:
                        if request(base, "/healthz", timeout=1)["http"] == 200:
                            break
                    except OSError:
                        pass
                if process.poll() is not None:
                    raise RuntimeError("Fixture server exited before readiness.")
                sleep(.15)
            else:
                raise TimeoutError("Fixture server never became ready.")

            def query(text, mode="bm25", top_k=10):
                return request(base, "/api/search", {"mode": mode, "query": text, "top_k": top_k})

            output = {"empty_input": query(" "), "invalid_input": query("TC11", top_k=0),
                      "unavailable": query("TC11 missing", "hybrid"), "internal": query("TC11 internal")}
            assert [case["http"] for case in output.values()] == [200, 422, 503, 500], output
            assert output["empty_input"]["body"]["results"] == []
            assert "private-fixture-error" not in str(output["internal"]["body"])

            output["timeout"] = query("TC11 slow")
            victim = int((out / "slow-worker.pid").read_text(encoding="ascii"))
            output["timed_out_worker_pid"] = victim
            output["timed_out_worker_alive_after_http_504"] = worker_alive(victim)
            output["timed_out_worker_completed"] = (out / "slow-completed").exists()
            output["followup"] = query("TC11 next")
            save(out / "result.json", output)
            timeout = output["timeout"]
            assert timeout["http"] == 504 and 29000 <= timeout["elapsed_ms"] <= 34000, timeout
            assert timeout["body"]["detail"]["request_id"] == timeout["request_id"]
            assert "results" not in timeout["body"]
            assert not output["timed_out_worker_alive_after_http_504"] and not output["timed_out_worker_completed"]
            assert output["followup"]["http"] == 200 and output["followup"]["body"]["fixture_pid"] != victim
            assert all(case.get("request_id") for case in output.values() if isinstance(case, dict))
            print(f"504 after {timeout['elapsed_ms']} ms, worker {victim} stopped, "
                  f"followup 200 via worker {output['followup']['body']['fixture_pid']}")
        finally:
            (out / "shutdown").touch()
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=10)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--serve", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    (fixture_server if args.serve else checks)(args.out.resolve())


if __name__ == "__main__":
    main()
