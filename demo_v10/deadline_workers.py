"""Persistent search workers with a hard, process-level deadline (default 90s, VTLS_SEARCH_TIMEOUT_S)."""

import logging
import os
from multiprocessing import get_context
from threading import Lock
from time import monotonic


class DemoError(RuntimeError):
    pass


def _search_timeout_seconds(default: float = 90.0) -> float:
    raw = os.environ.get("VTLS_SEARCH_TIMEOUT_S")
    if raw is None or not raw.strip():
        return default
    value = float(raw)
    if value <= 0:
        raise ValueError("VTLS_SEARCH_TIMEOUT_S must be positive")
    return value


SEARCH_TIMEOUT_S = _search_timeout_seconds(90.0)
LOAD_TIMEOUT_S = 240
LOG = logging.getLogger(__name__)
LANE_MODES = {"bm25": ("bm25",), "model": ("dense", "hybrid", "hybrid_rerank")}


class DeadlineExceeded(TimeoutError):
    """Search exceeded its deadline."""


class QueueTimeout(DeadlineExceeded):
    """The request was never sent to the worker."""


class DispatchedTimeout(DeadlineExceeded):
    """The request was sent and its worker was stopped."""


class WorkerError(RuntimeError):
    """An unexpected error happened inside a search worker."""


def serve(pipe, factory):
    service = factory()
    with pipe:
        while True:
            try:
                operation, args = pipe.recv()
            except (EOFError, OSError):
                return
            try:
                if operation == "load":
                    service.load_lane(*args)
                    value = None
                elif operation == "detail":
                    service.ensure("bm25")
                    value = service.detail(*args)
                else:
                    value = service.search(*args)
                reply = ("ok", value)
            except DemoError as exc:
                reply = ("unavailable", str(exc))
            except KeyError:
                if operation != "detail":
                    LOG.exception("Unexpected lookup failure in %s", operation)
                reply = ("not_found" if operation == "detail" else "error", None)
            except Exception:
                LOG.exception("Unexpected worker failure in %s", operation)
                reply = ("error", None)
            try:
                pipe.send((*reply, service.status()))
            except (EOFError, OSError):
                return


class Worker:
    def __init__(self, lane, status, factory):
        self.lane = lane
        self.modes = LANE_MODES[lane]
        self.initial = {mode: status[mode] for mode in self.modes}
        self.states = self.initial
        self.factory = factory
        self.ctx = get_context("spawn")
        self.lock = Lock()
        self.process = None
        self.pipe = None
        self.latest_status = None

    def start(self):
        parent, child = self.ctx.Pipe()
        process = self.ctx.Process(
            target=serve,
            args=(child, self.factory),
            name=f"vtls-v10-{self.lane}",
            daemon=True,
        )
        try:
            process.start()
        except BaseException:
            parent.close()
            raise
        finally:
            child.close()
        self.process, self.pipe = process, parent

    def stop(self):
        if self.process is None:
            return
        process = self.process
        if process.is_alive():
            process.terminate()
        process.join(1)
        if process.is_alive():
            process.kill()
            process.join(2)
        if process.is_alive():
            raise WorkerError("Could not stop the search worker.")
        LOG.info("Stopped search worker lane=%s pid=%s exit=%s", self.lane, process.pid, process.exitcode)
        self.pipe.close()
        process.close()
        self.process = self.pipe = None
        self.states = self.initial

    def call(self, operation, args, deadline):
        remaining = deadline - monotonic()
        if remaining <= 0 or not self.lock.acquire(timeout=remaining):
            raise QueueTimeout()
        try:
            if self.process is None or not self.process.is_alive():
                self.stop()
                self.start()
            if monotonic() >= deadline:
                raise QueueTimeout()
            mode = args[0] if operation != "detail" else "bm25"
            state = self.states[mode]
            if state["phase"] == "idle":
                self.states = {**self.states, mode: {**state, "phase": "loading"}}
            try:
                self.pipe.send((operation, args))
                if not self.pipe.poll(max(0, deadline - monotonic())):
                    raise DispatchedTimeout()
                code, value, status_snapshot = self.pipe.recv()
                if monotonic() >= deadline:
                    raise DispatchedTimeout()
            except DispatchedTimeout:
                self.stop()
                raise
            except (EOFError, OSError) as exc:
                self.stop()
                raise WorkerError("Search worker disconnected.") from exc
            self.latest_status = status_snapshot
            modes = status_snapshot["modes"]
            self.states = {m: modes[m] for m in self.modes}
            if code == "unavailable":
                raise DemoError(value)
            if code == "not_found":
                raise KeyError(args[0])
            if code != "ok":
                raise WorkerError("Search worker reported an internal error.")
            return value
        finally:
            self.lock.release()

    def close(self):
        with self.lock:
            self.stop()


class Workers:
    def __init__(self, factory):
        self.initial = factory().status()
        self.lanes = {name: Worker(name, self.initial["modes"], factory) for name in LANE_MODES}

    def status(self):
        merged = dict(self.initial)
        bm25_snap = self.lanes["bm25"].latest_status
        model_snap = self.lanes["model"].latest_status
        if bm25_snap:
            for key in (
                "bm25_load_ms",
                "record_counts",
                "source_counts",
                "law_counts",
                "pinned_sha256",
                "sources",
                "filter_law_ids",
                "filter_record_types",
                "targets",
                "dataset_version",
                "index_version",
                "snapshot",
            ):
                if key in bm25_snap and bm25_snap[key] is not None:
                    merged[key] = bm25_snap[key]
        if model_snap and model_snap.get("dense_binding"):
            merged["dense_binding"] = model_snap["dense_binding"]
        merged["modes"] = {
            mode: state
            for lane in self.lanes.values()
            for mode, state in lane.states.items()
        }
        return merged

    def request(self, mode, operation, args, deadline):
        if operation == "search" and self.initial["modes"][mode]["phase"] == "disabled":
            raise DemoError(self.initial["modes"][mode]["message"])
        return self.lanes["bm25" if mode == "bm25" else "model"].call(operation, args, deadline)

    def close(self):
        for lane in self.lanes.values():
            lane.close()
