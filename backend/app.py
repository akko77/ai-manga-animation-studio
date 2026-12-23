import re
import sqlite3
from pathlib import Path

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .store import Edit, Thumbnail, Undo
from .library import routes
from . import assets, comparison, dialogue, exports, generation, materials, projects, prompts, recycle

ROOT = Path(__file__).resolve().parents[1]


def create_app(home=None, config=None):
    home = Path(home) if home else ROOT/"data"
    registry = projects.Projects(home, config or home/"tools.local.json")
    app = FastAPI(title="AI Manga Animation Studio", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.projects = registry
    app.include_router(projects.routes(registry))
    api = APIRouter(prefix="/api/p/{pid}")
    resolve = registry.resolve
    api.include_router(routes(resolve))
    api.include_router(comparison.routes(resolve))
    api.include_router(assets.routes(resolve))
    api.include_router(dialogue.routes(resolve))
    api.include_router(materials.routes(resolve))
    api.include_router(prompts.routes(resolve))
    api.include_router(generation.routes(resolve))
    api.include_router(exports.routes(resolve))

    @app.exception_handler(OSError)
    @app.exception_handler(ValueError)
    @app.exception_handler(sqlite3.Error)
    async def project_error(request, exc):
        return JSONResponse({"detail":"无法读写项目，请核对文件、目录权限、格式及可用空间"},status_code=409)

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

    @api.post("/books/pick")
    def pick(pid: str, directory: bool = False, target: str = "", expected: int | None = None):
        return registry.pick(pid, directory, target, expected)

    @api.get("/recycle")
    def trash(lib=Depends(resolve)):
        return recycle.items(lib.store)

    @api.post("/scenes/{scene}/recycle")
    def change_trash(scene: str, body: recycle.Change, lib=Depends(resolve)):
        return recycle.change(lib.store, scene, body)

    @api.get("/scenes/{scene}/layout")
    def read(scene: str, lib=Depends(resolve)):
        result = lib.store.read(scene)
        return result

    @api.put("/scenes/{scene}/layout")
    def write(scene: str, body: Edit, lib=Depends(resolve)):
        return lib.store.apply(scene, body)

    @api.post("/scenes/{scene}/layout/undo")
    def undo(scene: str, body: Undo, lib=Depends(resolve)):
        return lib.store.apply(scene, body)

    @api.patch("/shots/{sid}/thumbnail")
    def focus(sid: str, body: Thumbnail, lib=Depends(resolve)):
        return lib.store.focus(sid, body)

    @api.post("/scenes/{scene}/snapshots")
    def snapshot(scene: str, expected: int, lib=Depends(resolve)):
        return lib.store.snapshot(scene, expected)

    @api.get("/media/{key}")
    def image(key: str, lib=Depends(resolve)):
        if not re.fullmatch(r"[\w-]+",key):
            raise HTTPException(404,"无效媒体标识")
        path = lib.media(key)
        if not path:
            for ext in (".jpg",".jpeg",".png",".webp"):
                candidate=lib.base/"images"/(key+ext)
                if candidate.is_file():
                    path=candidate
                    break
        if not path or not path.is_file() or not path.resolve().is_relative_to(lib.base):
            raise HTTPException(404, "本项目未找到图片")
        return FileResponse(path)

    app.include_router(api)
    dist = ROOT / "frontend/dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app
