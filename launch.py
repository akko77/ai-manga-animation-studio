"""Start the local application and open a browser after startup."""
import argparse
import asyncio
import webbrowser

import uvicorn

from backend.app import create_app, ROOT


class LocalServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started and not args.no_browser:
            await asyncio.to_thread(webbrowser.open, f"http://127.0.0.1:{args.port}/")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=18760)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not (ROOT / "frontend/dist/index.html").exists():
        raise SystemExit("Build frontend first: cd frontend && npm ci && npm run build")
    LocalServer(uvicorn.Config(create_app(),host="127.0.0.1",port=args.port)).run()
