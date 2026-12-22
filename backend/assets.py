"""Reusable references scoped to a single project, independent of shot layout."""
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image
from pydantic import Field, ValidationError

from .store import StrictModel
from . import materials


class Draft(StrictModel):
    id: str = ""
    expected: int = Field(ge=0)
    kind: Literal["角色", "造型", "音色", "背景", "画风", "道具", "其他"]
    name: str = Field(min_length=1, max_length=100)
    owner: str = ""
    note: str = Field(default="", max_length=5000)
    keep: list[str] = Field(default_factory=list)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS catalog_item(
        id TEXT PRIMARY KEY, revision INTEGER NOT NULL, kind TEXT NOT NULL,
        name TEXT NOT NULL, owner TEXT REFERENCES catalog_item(id),
        note TEXT, files TEXT NOT NULL)""")


def current(db, uid, expected):
    row = db.execute("SELECT revision,kind,files FROM catalog_item WHERE id=?", (uid,)).fetchone()
    if not row:
        raise HTTPException(404, "本项目中找不到这条资料，请重新打开素材库")
    if row[0] != expected:
        raise HTTPException(409, "其他窗口已修改这条资料，请保留输入并重新打开素材库")
    return row[1], json.loads(row[2])


def file_path(lib, digest):
    folder = lib.base / "assets"
    path = folder / digest
    if not re.fullmatch("[0-9a-f]{64}", digest) or path.resolve() != lib.base.resolve()/"assets"/digest:
        raise HTTPException(409, "项目素材路径异常")
    return path


def media_type(path, voice):
    if voice:
        with path.open("rb") as stream:
            data = stream.read(128)
        if data.startswith(b"RIFF") and data[8:12] == b"WAVE" and len(data) >= 44:
            return "audio/wav"
        if data.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")) and len(data) > 10:
            return "audio/mpeg"
        if data.startswith(b"fLaC"):
            return "audio/flac"
        if data.startswith(b"OggS") and (b"OpusHead" in data[:128] or b"vorbis" in data[:128]):
            return "audio/ogg"
        raise HTTPException(422, "音色请选择 WAV、MP3、FLAC 或 OGG 文件")
    try:
        with Image.open(path, formats=["PNG","JPEG","WEBP"]) as image:
            mime = Image.MIME[image.format]
            image.verify()
            return mime
    except (ValueError, OSError, SyntaxError, Image.DecompressionBombError):
        raise HTTPException(422, "无法读取图片，请选择 PNG、JPEG 或 WebP")


def save(lib, draft, uploads, folder):
    voice = draft.kind == "音色"
    if draft.owner and draft.kind not in ("造型", "音色"):
        raise HTTPException(422, "请检查角色关联")
    if sum(f.size or 0 for f in uploads) > 128 * 1024**2:
        raise HTTPException(413, "本次附件超过 128 MB，请分批添加")
    pending = {}
    for upload in uploads:
        if (upload.size or 0) > 32 * 1024**2:
            raise HTTPException(413, "单个文件不能超过 32 MB")
        path = lib.stage_content(folder, upload.file)
        name = Path((upload.filename or "").replace("\\", "/")).name
        pending.setdefault(path.name, dict(key=path.name, name=name, mime=media_type(path, voice)))

    with lib.store.transaction(True) as db:
        old = []
        if draft.id:
            kind, old = current(db, draft.id, draft.expected)
            if kind != draft.kind:
                raise HTTPException(422, "不能改变已有资料的类别")
        elif draft.expected:
            raise HTTPException(409, "新资料的版本不正确")
        if draft.owner and not db.execute(
                "SELECT 1 FROM catalog_item WHERE id=? AND kind='角色'", (draft.owner,)).fetchone():
            raise HTTPException(422, "本项目没有这个角色，请重新选择")
        files = {f["key"]: f for f in old if f["key"] in draft.keep}
        if set(draft.keep) != files.keys():
            raise HTTPException(422, "附件与原资料不符")
        if draft.id:
            materials.protect(db,draft.id,files.keys() | pending.keys())
        for digest, info in pending.items():
            dest = file_path(lib, digest).parent
            dest.mkdir(exist_ok=True)
            lib.commit_file(folder/digest, dest)
            files.setdefault(digest, info)
        uid = draft.id or uuid4().hex
        db.execute("""INSERT INTO catalog_item(id,revision,kind,name,owner,note,files) VALUES (?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET revision=excluded.revision, name=excluded.name,
            owner=excluded.owner, note=excluded.note, files=excluded.files""",
            (uid, draft.expected+1, draft.kind, draft.name, draft.owner or None,
             draft.note, json.dumps(list(files.values()))))
    return {"id": uid}


def routes(resolve):
    api = APIRouter(prefix="/assets")

    @api.get("")
    def listing(lib=Depends(resolve)):
        with lib.store.transaction() as db:
            return [dict(id=uid, revision=rev, kind=kind, name=name,
                         owner=owner or "", note=note, files=json.loads(files))
                    for uid,rev,kind,name,owner,note,files in
                    db.execute("SELECT id,revision,kind,name,owner,note,files FROM catalog_item ORDER BY rowid DESC")]

    @api.post("")
    def submit(draft: str = Form(), files: list[UploadFile] | None = None, lib=Depends(resolve)):
        try:
            item = Draft.model_validate_json(draft)
        except ValidationError:
            raise HTTPException(422, "请检查名称、类别及资料长度")
        with TemporaryDirectory(dir=lib.base) as folder:
            return save(lib, item, files or [], Path(folder))

    @api.delete("/{uid}")
    def remove(uid: str, expected: int, lib=Depends(resolve)):
        with lib.store.transaction(True) as db:
            current(db, uid, expected)
            materials.protect(db,uid)
            if db.execute("SELECT 1 FROM dialogue WHERE role=?", (uid,)).fetchone():
                raise HTTPException(409, "请先在台词中更换发声者，归档台词也会保留关联")
            if db.execute("SELECT 1 FROM catalog_item WHERE owner=?", (uid,)).fetchone():
                raise HTTPException(409, "请先解除该角色的造型和音色关联")
            db.execute("DELETE FROM catalog_item WHERE id=?", (uid,))
        return {"id": uid}

    @api.get("/{uid}/{digest}")
    def media(uid: str, digest: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            row = db.execute("SELECT files FROM catalog_item WHERE id=?", (uid,)).fetchone()
        for info in json.loads(row[0]) if row else []:
            if info["key"] == digest:
                path = file_path(lib, digest)
                if path.is_file():
                    return FileResponse(path, media_type=info["mime"], headers={"X-Content-Type-Options":"nosniff"})
        raise HTTPException(404, "附件不存在，请重新添加")

    return api
