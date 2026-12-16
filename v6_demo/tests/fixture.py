"""Synthetic backend for the TC-11 HTTP test, served on a separate listener."""

import os
from pathlib import Path
from time import sleep

from v6_demo.api import create_app
from v6_demo.backend import DemoError, Service


class FixtureService(Service):
    def search(self, mode, query, top_k):
        if mode == "hybrid":
            raise DemoError("Backend model không sẵn sàng trong fixture.")
        if query == "TC11 internal":
            raise RuntimeError("private-fixture-error")
        if query == "TC11 slow":
            out = Path(os.environ["VTLS_TC11_FIXTURE"])
            (out / "slow-worker.pid").write_text(str(os.getpid()), encoding="ascii")
            for _ in range(450):
                sleep(.1)
            (out / "slow-completed").touch()
        return {"mode": mode, "query": query, "results": [], "fixture_pid": os.getpid()}


def app():
    return create_app(service_factory=FixtureService)
