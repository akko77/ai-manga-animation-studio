"""Own the ASGI thread so test shutdown never needs to kill a Windows process tree."""
import os
from pathlib import Path
import socket
import sys
import subprocess
import tempfile
import threading
import time

import uvicorn

from PIL import Image
from backend import projects as registry
from backend.app import ROOT, create_app
from backend.library import Library, Studio
from backend.projects import Creation


def run():
    tmp = ROOT / "tmp"
    tmp.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=tmp) as test_dir, socket.socket() as sock:
        home = Path(test_dir)
        Library(Studio(home/"studio.sqlite3",demo=True))
        # Replace only the native OS dialog with local fixtures in this test process.
        originals=home/"选定目录"
        originals.mkdir()
        for n,color in [(2,"teal"),(10,"navy")]:
            Image.new("RGB",(400,600),color).save(originals/f"{n}.png")
        registry.browse=lambda directory:str(originals if directory else originals/"2.png")
        app = create_app(home, ROOT/"data/tools.local.json")
        projects = app.state.projects
        root = projects.old_root() if os.environ.get("PH_TEST_LOCAL") else None
        demo = projects.create(Creation(name="测试样例",library=str(root or "")),"demo")
        os.environ["STUDIO_TEST_DEMO"] = demo["id"]
        sock.bind(("127.0.0.1", 0))
        os.environ["PH_TEST_URL"] = f"http://127.0.0.1:{sock.getsockname()[1]}"
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]},daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(.05)
            else:
                raise RuntimeError("Test server did not start")
            return subprocess.call(["node","node_modules/@playwright/test/cli.js","test",*sys.argv[1:]],
                                   cwd=ROOT / "frontend")
        finally:
            server.should_exit = True
            thread.join(timeout=5)


if __name__ == "__main__":
    raise SystemExit(run())
