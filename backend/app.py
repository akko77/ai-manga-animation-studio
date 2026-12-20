import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .store import Edit, Studio, Thumbnail, Undo, sample
from .library import Library, routes
from . import comparison

ROOT = Path(__file__).resolve().parents[1]


def media_paths():
    config = ROOT / "data" / "media.local.json"
    custom = json.loads(config.read_text(encoding="utf-8-sig")) if config.exists() else {}
    keys = [c["id"] for c in sample()] + [f"p{n}" for n in range(34, 37)]
    media = {}
    for key in keys:
        path = ROOT / "data" / custom.get(key, f"images/{key}.jpg")
        if path.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}:
            media[key] = path
    return media


def create_app():
    studio = Studio(Path(os.environ.get("PH_DB", ROOT / "data/studio.sqlite3")))
    app = FastAPI(title="PH Studio", docs_url=None, redoc_url=None, openapi_url=None)
    media = media_paths()
    lib = Library(studio, ROOT / "data/tools.local.json")
    app.include_router(routes(lib))
    app.include_router(comparison.routes(studio))
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.middleware("http")
    async def protect(request: Request, call_next):
        origin = request.headers.get("origin")
        if ((origin and origin != str(request.base_url).rstrip("/"))
                or request.headers.get("sec-fetch-site") == "cross-site"
                or (request.method not in ("GET", "HEAD")
                    and request.headers.get("x-studio") != "1")):
            return JSONResponse({"detail": "仅允许本机工作台请求"}, status_code=403)
        response = await call_next(request)
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/scenes/{scene}/layout")
    def read(scene: str):
        result = studio.read(scene)
        for card in result["cards"]:
            if card["id"] in media and not card.get("crop"):
                card["source"] = media[card["id"]].name
        return result

    @app.put("/api/scenes/{scene}/layout")
    def write(scene: str, body: Edit):
        return studio.apply(scene, body)

    @app.post("/api/scenes/{scene}/layout/undo")
    def undo(scene: str, body: Undo):
        return studio.apply(scene, body)

    @app.patch("/api/shots/{sid}/thumbnail")
    def focus(sid: str, body: Thumbnail):
        return studio.focus(sid, body)

    @app.post("/api/scenes/{scene}/snapshots")
    def snapshot(scene: str, expected: int):
        return studio.snapshot(scene, expected)

    @app.get("/api/media/{key}")
    def image(key: str):
        path = lib.media(key) or media.get(key)
        if not path or not path.is_file() or not path.resolve().is_relative_to(path.parent.resolve()):
            raise HTTPException(404, "本机未找到示例图片")
        return FileResponse(path)

    dist = ROOT / "frontend/dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app
