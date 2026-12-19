"""Own the ASGI thread so test shutdown never needs to kill a Windows process tree."""
import os
import socket
import subprocess
import tempfile
import threading
import time

import uvicorn

from backend.app import ROOT, create_app


def run():
    tmp = ROOT / "tmp"
    tmp.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp) as test_dir, socket.socket() as sock:
        os.environ["PH_DB"] = str(tmp / test_dir / "test.sqlite3")
        sock.bind(("127.0.0.1", 0))
        os.environ["PH_TEST_URL"] = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(create_app(), log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            else:
                raise RuntimeError("Test server did not start")
            return subprocess.call(["node","node_modules/@playwright/test/cli.js","test"],
                                   cwd=ROOT / "frontend")
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(run())
