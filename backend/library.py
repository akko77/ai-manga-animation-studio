"""Local books, immutable page revisions, and shot bindings."""
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import threading
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal
from uuid import uuid4

import pypdfium2 as pdfium
from fastapi import Depends, APIRouter, HTTPException, UploadFile
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
from pydantic import Field, model_validator

from .store import Studio, StrictModel
from .scene_names import Rename, rename, scene_list
from . import assets, books, comparison, dialogue, episodes, exports, generation, materials, mobi, prompts

IMAGE_TYPES = {".jpg", ".jpeg", ".webp", ".png", ".bmp"}
PDF_LOCK = threading.Lock()  # PDFium must not be called concurrently
EXTRACT_LOCK = threading.Lock()
MAX_FILE = 1024**3


def natural(name):
    return [int(v) if v.isdigit() else v.casefold() for v in re.split(r"(\d+)", name)]


def key():
    return uuid4().hex


class Box(StrictModel):
    id: str = Field(min_length=1, max_length=64)
    x: float = Field(ge=0, lt=1)
    y: float = Field(ge=0, lt=1)
    r: float = Field(gt=0, le=1)
    b: float = Field(gt=0, le=1)

    @model_validator(mode="after")
    def size(self):
        if self.x >= self.r or self.y >= self.b:
            raise ValueError("空区域")
        return self

    def pixels(self, w, h):
        x, y = min(w-1, round(w*self.x)), min(h-1, round(h*self.y))
        return x, y, max(x+1, round(w*self.r)), max(y+1, round(h*self.b))


class PageEdit(StrictModel):
    expected: int = Field(ge=0)
    status: Literal["pending", "fix", "done"]
    boxes: list[Box] = Field(max_length=250)


class Transfer(StrictModel):
    revision: int
    expectedLayout: int
    scene: str
    ids: list[str] = Field(min_length=1, max_length=250)
    replace: str | None = None
    supplement: str | None = None
    newScene: bool = False
    episode: episodes.Assignment | None = None


def fingerprint(path):
    stat = path.stat()
    return [stat.st_size, stat.st_mtime_ns]


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def pdf_page(path, page=None):
    with PDF_LOCK, pdfium.PdfDocument(path) as doc:
        if page is None:
            return len(doc)
        with closing(doc[page-1]) as p:
            w, h = p.get_size()
            with closing(p.render(scale=2600/max(w,h))) as bitmap:
                return bitmap.to_pil().convert("RGB").copy()


def verify_image(im):
    if im.width * im.height > 65_000_000 or im.format not in ("PNG","JPEG","WEBP","BMP"):
        raise ValueError("unsupported image")


class Library:
    def __init__(self, studio: Studio, config=None, *, project=False):
        self.project = project
        self.store = studio
        self.base = studio.path.parent
        self.sources = self.base / "sources"
        self.cache = self.base / ("cache/pages" if project else "pages")
        self.crops = self.base / "crops"
        for folder in (self.sources, self.cache, self.crops):
            if not folder.resolve().is_relative_to(self.base.resolve()):
                raise HTTPException(409,"项目存储目录异常")
            folder.mkdir(parents=True, exist_ok=True)
        self.library = self.extractor = None
        if config and config.is_file():
            settings = json.loads(config.read_text(encoding="utf-8-sig"))
            if not project and settings.get("library"):
                self.library = (config.parent/settings["library"]).resolve()
            if settings.get("extractor"):
                self.extractor = (config.parent/settings["extractor"]).resolve()
        self.origins = {}
        self.migrate()
        with self.store.transaction(True) as db:
            episodes.setup(db)
            assets.setup(db)
            dialogue.setup(db)
            materials.setup(db)
            prompts.setup(db)
            generation.setup(db)
            exports.setup(db)
            db.execute("""CREATE TABLE IF NOT EXISTS book_info(
                       id TEXT PRIMARY KEY REFERENCES book(id), revision INTEGER, body TEXT)""")

    def migrate(self):
        with self.store.transaction() as db:
            if db.execute("PRAGMA user_version").fetchone()[0] == 4:
                return
        # An online backup is consistent even if an older instance is still reading.
        backup = self.base / ("before-library-" + key() + ".sqlite3")
        with closing(sqlite3.connect(self.store.path)) as src, closing(sqlite3.connect(backup)) as dest:
            src.backup(dest)
            if dest.execute("pragma integrity_check").fetchone()[0] != "ok":
                raise RuntimeError("备份未通过检查")
        with self.store.transaction(True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 4:
                return
            if version == 1:
                self.create_library_tables(db)
            if version < 3:
                comparison.create_tables(db)
            db.execute("ALTER TABLE reading_pair ADD COLUMN category TEXT NOT NULL DEFAULT ''")
            db.execute("ALTER TABLE reading_pair ADD COLUMN note TEXT NOT NULL DEFAULT ''")
            db.execute("PRAGMA user_version=4")

    @staticmethod
    def create_library_tables(db):
        db.execute("""CREATE TABLE book(id TEXT PRIMARY KEY, title TEXT, kind TEXT,
                   files TEXT, pages INTEGER, digest TEXT UNIQUE)""")
        db.execute("""CREATE TABLE page_edit(book TEXT REFERENCES book(id), page INTEGER,
                   revision INTEGER, status TEXT, boxes TEXT,
                   PRIMARY KEY(book,page,revision))""")
        db.execute("CREATE TABLE scene_title(id TEXT PRIMARY KEY REFERENCES scene(id),title TEXT)")
        db.execute("""CREATE TABLE source_history(shot TEXT REFERENCES shot(id),
                   revision INTEGER, content TEXT, focus TEXT, PRIMARY KEY(shot,revision))""")

    def catalog(self):
        if not self.library or not self.library.is_dir():
            return {}
        entries = {}
        for paths in (self.library.glob("*.pdf"), self.library.rglob("*.mobi")):
            for p in sorted(paths, key=lambda f:natural(f.name)):
                if p.is_file() and p.resolve().is_relative_to(self.library):
                    entries[p.relative_to(self.library).as_posix()] = p
        return entries

    def file_path(self, item):
        if not self.project:
            return Path(item["path"])
        name = item["path"]
        if "origin" in item:
            root = self.origins.get(item["origin"])
        else:
            root = self.library if item.get("external") else self.sources
        if not root or not name or Path(name).anchor:
            return None
        path = (root/name).resolve()
        return path if path.is_relative_to(root.resolve()) else None

    def available(self, item):
        try:
            path = self.file_path(item)
            return path is not None and path.is_file() and fingerprint(path)==item["stamp"]
        except OSError:
            return False

    def pick(self, origin, target="", expected=None):
        root = self.origins[origin]
        if root.is_dir():
            files = [(p.relative_to(root.parent).as_posix(),p) for p in root.rglob("*")
                     if p.suffix.lower() in IMAGE_TYPES and p.is_file() and p.resolve().is_relative_to(root)]
            files.sort(key=lambda item:natural(item[0]))
        else:
            files = [(root.name,root)] if root.is_file() and root.suffix.lower() in IMAGE_TYPES | {".pdf",".mobi"} else []
        if not files:
            raise HTTPException(422,"请选择 PDF、图像型 MOBI、图片或包含图片的文件夹")
        return self.register(files, origin=origin, target=target, expected=expected)

    def register(self, files, *, reference=False, origin="", target="", expected=None, staged=False):
        paths = [f[1] for f in files]
        volumes = {".pdf":"pdf", ".mobi":"mobi"}
        kind = volumes.get(paths[0].suffix.lower(), "images")
        if len(files)>1 and any(p.suffix.lower() in volumes for p in paths):
            raise HTTPException(422,"一次请只选一份 PDF、MOBI 或一批图片")
        try:
            if kind=="pdf":
                count = pdf_page(paths[0])
            elif kind=="mobi":
                records = mobi.image_records(paths[0])
                count = len(records)
            else:
                count = len(files)
                for path in paths:
                    with Image.open(path) as im:
                        verify_image(im)
                        im.verify()
            if not count:
                raise ValueError("empty")
        except Exception as exc:
            raise HTTPException(422,"文件损坏、已加密或格式暂不支持") from exc
        # Staged files are named by the digest computed while streaming them.
        ident = hashlib.sha256(''.join(p.stem if staged else digest(p) for p in paths).encode()).hexdigest()
        with self.store.transaction(True) as db:
            if not target:
                row = db.execute("SELECT id FROM book WHERE digest=?", (ident,)).fetchone()
                if row:
                    target = row[0]
                    current, _, expected, _ = books.get(db,target)
                    if all(self.available(f) for f in current):
                        return {"id":target, "reused":True}
            if target:
                books.check_source(db,target,expected,ident)
            if staged:
                files = [(name,self.commit_file(path)) for name,path in files]
            detail = self.describe(files,origin)
            if kind=="mobi":
                detail[0]["records"] = records
            if target:
                db.execute("UPDATE book SET files=? WHERE id=?", (json.dumps(detail),target))
                db.execute("""INSERT INTO book_info(id,revision) VALUES (?,1)
                              ON CONFLICT(id) DO UPDATE SET revision=revision+1""",(target,))
                return dict(id=target,reused=True)
            name = Path(files[0][0]).stem
            if len(files)>1:
                name = Path(files[0][0]).parent.name or f"{name} 等 {count} 张"
            bid=key()
            db.execute("INSERT INTO book VALUES (?,?,?,?,?,?)",
                       (bid,name,kind,json.dumps(detail),count,ident))
            return {"id":bid,"reused":False}

    def describe(self, files, origin):
        detail = [dict(name=name, path=str(p.resolve()), stamp=fingerprint(p)) for name,p in files]
        if self.project:
            for item in detail:
                file = Path(item["path"])
                external = bool(origin) or not file.is_relative_to(self.sources.resolve())
                if origin:
                    root = self.origins[origin]
                    item["origin"] = origin
                else:
                    root = self.library if external else self.sources
                if not root or not file.is_relative_to(root.resolve()):
                    raise HTTPException(422,"原件不属于本项目书库")
                item.update(path=file.relative_to(root.resolve()).as_posix(),external=external)
        return detail

    def commit_file(self, staged, folder=None):
        dest = (folder or self.sources)/staged.name
        if not dest.exists():
            staged.replace(dest)
        elif dest.is_symlink() or (staged.exists() and digest(dest)!=staged.stem):
            raise HTTPException(409,"项目内已有副本异常，请先核对文件")
        return dest

    @staticmethod
    def stage_file(folder, name, stream):
        suffix = Path(name).suffix.lower()
        if suffix not in IMAGE_TYPES | {".pdf",".mobi"}:
            raise HTTPException(422, "支持 PDF、图像型 MOBI、JPG、PNG、BMP 和 WebP")
        return name, Library.stage_content(folder, stream, suffix)

    @staticmethod
    def stage_content(folder, stream, suffix=""):
        temp = Path(folder)/"upload.part"
        checksum = hashlib.sha256()
        with temp.open("xb") as out:
            while block:=stream.read(1024**2):
                if out.tell()+len(block)>MAX_FILE:
                    raise HTTPException(413,"单文件请控制在 1 GB 内")
                checksum.update(block)
                out.write(block)
        return temp.replace(Path(folder)/(checksum.hexdigest()+suffix))

    def copy_source(self, bid, expected):
        with self.store.transaction() as db:
            files, _, rev, _ = books.get(db,bid)
        self.store.check(rev,expected)
        if not all(self.available(f) for f in files):
            raise HTTPException(409,"原件已移动或变化，请先重新定位")
        with TemporaryDirectory(dir=self.sources) as folder:
            items = []
            for f in files:
                with self.file_path(f).open("rb") as stream:
                    items.append(self.stage_file(folder,f["name"],stream))
            return self.register(items,target=bid,expected=expected,staged=True)

    def upload(self, files, *, reference=False):
        if not files:
            raise HTTPException(422,"没有可用图片")
        with TemporaryDirectory(dir=self.sources) as folder:
            items = [self.stage_file(folder,(part.filename or "").replace("\\","/"),part.file)
                     for part in sorted(files,key=lambda f:natural(f.filename or ""))]
            return self.register(items,reference=reference,staged=True)

    def book(self,bid,n):
        with self.store.transaction() as db:
            row=db.execute("SELECT kind,files,pages FROM book WHERE id=?", (bid,)).fetchone()
        if not row or not 1<=n<=row[2]:
            raise HTTPException(404,"书或页面不存在")
        return row[0],json.loads(row[1])[0 if row[0] in ("pdf","mobi") else n-1]

    def render(self,bid,n):
        kind,item=self.book(bid,n)
        output=self.cache/f"{bid}-{n}.png"
        if output.exists():
            return output
        original=self.file_path(item)
        if not self.available(item):
            raise HTTPException(409,"原件已移动或变化，请重新导入核对")
        tmp=self.cache/(key()+".png")
        try:
            if kind=="pdf":
                im=pdf_page(original,n)
            elif kind=="mobi":
                im=mobi.read_image(original,item["records"][n-1])
            else:
                with Image.open(original) as src:
                    verify_image(src)
                    im=ImageOps.exif_transpose(src).convert("RGB")
            im.save(tmp,compress_level=2)
            if not output.exists():
                tmp.replace(output)
            return output
        except Exception as exc:
            if output.exists():
                return output
            raise HTTPException(422,"页面渲染失败，请检查文件") from exc
        finally:
            tmp.unlink(missing_ok=True)

    def detect(self,bid,n):
        path=self.render(bid,n)
        if not self.extractor:
            raise HTTPException(503,"未配置分格工具，仍可手动框选")
        python=self.extractor/("mangaetc/Scripts/python.exe" if os.name=="nt" else "mangaetc/bin/python")
        try:
            with self.store.transaction() as db:
                direction = json.loads(books.get(db,bid)[3] or "{}").get("direction","")
            with EXTRACT_LOCK:
                result=subprocess.run([str(python),"-B",str(Path(__file__).with_name("extract_worker.py")),str(path.resolve()),direction],
                    cwd=self.extractor, capture_output=True, check=True, timeout=100,
                    creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
            boxes=[Box(id=key(),x=x,y=y,r=r,b=b) for x,y,r,b in json.loads(result.stdout.splitlines()[-1])]
            return boxes
        except (OSError,subprocess.SubprocessError,IndexError,ValueError) as exc:
            raise HTTPException(503,"自动分格失败，请检查工具环境或手工修正") from exc

    def state(self,bid,n):
        _, item = self.book(bid,n)
        with self.store.transaction() as db:
            history=[dict(revision=r,status=s,boxes=json.loads(b)) for r,s,b in db.execute(
                """SELECT revision,status,boxes FROM page_edit
                   WHERE book=? AND page=? ORDER BY revision DESC""",(bid,n))]
            statuses=dict(db.execute("""SELECT page,status FROM page_edit WHERE book=?
                     ORDER BY revision""",(bid,)))
        return dict(history=history,statuses=statuses,missing=not self.available(item))

    @staticmethod
    def latest(db,bid,n):
        row=db.execute("""SELECT revision, boxes FROM page_edit WHERE book=? AND page=?
                     ORDER BY revision DESC LIMIT 1""",(bid,n)).fetchone()
        return (row[0],json.loads(row[1])) if row else (0,[])

    def save(self,bid,n,edit):
        self.book(bid,n)
        if len({box.id for box in edit.boxes})!=len(edit.boxes):
            raise HTTPException(422,"分格标识重复")
        with self.store.transaction(True) as db:
            rev,_=self.latest(db,bid,n)
            self.store.check(rev,edit.expected)
            db.execute("INSERT INTO page_edit VALUES (?,?,?,?,?)",
                       (bid,n,rev+1,edit.status,json.dumps([b.model_dump() for b in edit.boxes])))
        return {"revision":rev+1}

    def transfer(self,bid,n,body):
        if body.supplement and (body.newScene or body.replace):
            raise HTTPException(422,"补充来源不能同时新建或替换")
        if body.episode and not body.newScene:
            raise HTTPException(422,"请在剧集规划中调整已有场景的归属")
        if body.replace and (len(body.ids)!=1 or body.newScene):
            raise HTTPException(422,"替换只允许一格对应一个镜头")
        with self.store.transaction() as db:
            rev,boxes=self.latest(db,bid,n)
        self.store.check(rev,body.revision)
        chosen=[Box(**b) for b in boxes if b["id"] in body.ids]
        if len(chosen)!=len(body.ids):
            raise HTTPException(422,"选择包含无效分格")
        # Finish expensive image work before starting a write transaction.
        entries=[]
        with Image.open(self.render(bid,n)) as page:
            for box in chosen:
                rect=box.pixels(*page.size)
                token=hashlib.sha256(f"{bid}/{n}/{rect}".encode()).hexdigest()
                dest=self.crops/(token+".png")
                if not dest.is_file():
                    tmp=self.crops/(key()+".png")
                    try:
                        page.crop(rect).save(tmp,compress_level=2)
                        if not dest.exists():
                            tmp.replace(dest)
                    finally:
                        tmp.unlink(missing_ok=True)
                entries.append((box,token))
        with self.store.transaction(True) as db:
            self.store.check(self.latest(db,bid,n)[0],rev)
            scene=body.scene
            title=db.execute("SELECT title FROM book WHERE id=?",(bid,)).fetchone()[0]
            if body.newScene:
                scene=key()
                db.execute("INSERT INTO scene VALUES (?,0,?)",(scene,json.dumps(dict(shots=[],groups=[]))))
                db.execute("INSERT INTO scene_title VALUES (?, '')",(scene,))
                if body.episode:
                    episodes.attach(db,body.episode,scene)
            version,layout=self.store.current(db,scene)
            if not body.newScene:
                self.store.check(version,body.expectedLayout)
            order = {b["id"]:i for i,b in enumerate(boxes,1)}
            cards = [dict(book=bid,page=n,crop=token,panel=box.model_dump(),sourceRevision=rev,
                          source=f"{title} · P.{n} · 格 {order[box.id]:02}",region=f"第 {order[box.id]:02} 格",
                          pageKey=f"{bid}-{n}") for box,token in entries]
            if body.supplement:
                if not any(s["id"]==body.supplement for s in layout["shots"]):
                    raise HTTPException(404,"找不到目标镜头")
                materials.add_panels(db,scene,body.supplement,cards)
                return dict(scene=scene,ids=[body.supplement])
            ids=[]
            for card in cards:
                sid=body.replace or "M"+key()[:10]
                ids.append(sid)
                card["id"]=sid
                focus=json.dumps(dict(x=50,y=50,mode="cover"))
                if body.replace:
                    if not any(s["id"]==sid for s in layout["shots"]):
                        raise HTTPException(404,"找不到目标镜头")
                    old=db.execute("SELECT content,focus FROM shot WHERE id=? AND scene=?",(sid,scene)).fetchone()
                    if not old:
                        raise HTTPException(404,"找不到目标镜头")
                    db.execute("INSERT INTO source_history VALUES (?,?,?,?)",(sid,version,*old))
                    data=json.loads(old[0])
                    data.update(card)
                    db.execute("UPDATE shot SET content=?,focus=?,revision=revision+1 WHERE id=?",
                               (json.dumps(data),focus,sid))
                else:
                    layout["shots"].append(dict(id=sid,groupId=None))
                    db.execute("INSERT INTO shot VALUES (?,?,?,?,0)",(sid,scene,json.dumps(card),focus))
            db.execute("UPDATE scene SET revision=?,body=? WHERE id=?",
                       (version+1,json.dumps(layout),scene))
            return dict(scene=scene,ids=ids)

    def media(self,sid):
        with self.store.transaction() as db:
            row=db.execute("SELECT content FROM shot WHERE id=?",(sid,)).fetchone()
        if row:
            card=json.loads(row[0])
            if re.fullmatch(r"[a-f0-9]{64}",card.get("crop","")):
                return self.crops/(card["crop"]+".png")
        page=re.fullmatch(r"([a-f0-9]{32})-([0-9]{1,7})",sid)
        if page:
            return self.render(page[1],int(page[2]))
        return None


def routes(resolve):
    router=APIRouter()

    @router.get("/library")
    def index(lib=Depends(resolve)):
        with lib.store.transaction() as db:
            volumes=books.listing(db)
            scenes=scene_list(db)
            plans=episodes.listing(db)
            preview=comparison.preview_pages(db)
        return dict(books=volumes,scenes=scenes,episodes=plans,preview=preview,catalog=list(lib.catalog()))

    @router.post("/episodes")
    def create_episode(body:episodes.Plan, lib=Depends(resolve)):
        return episodes.save(lib.store,body)

    @router.put("/episodes/{eid}")
    def edit_episode(eid:str, body:episodes.Plan, lib=Depends(resolve)):
        return episodes.save(lib.store,body,eid)

    @router.delete("/episodes/{eid}")
    def delete_episode(eid:str, expected:int, lib=Depends(resolve)):
        return episodes.remove(lib.store,eid,expected)

    @router.patch("/scenes/{scene}/name")
    def set_name(scene: str, body: Rename, lib=Depends(resolve)):
        return rename(lib.store, scene, body)

    @router.post("/books/local")
    def local(name:str, reference:bool=False, lib=Depends(resolve)):
        p=lib.catalog().get(name)
        if not p:
            raise HTTPException(404,"请从书库列表选择卷册")
        return lib.register([(name,p)], reference=reference)

    @router.post("/books")
    def upload(files:list[UploadFile], reference:bool=False, lib=Depends(resolve)):
        return lib.upload(files, reference=reference)

    @router.patch("/books/{bid}")
    def update(bid:str, body:books.Update, lib=Depends(resolve)):
        return books.update(lib.store,bid,body)

    @router.get("/books/{bid}/source")
    def source(bid:str, lib=Depends(resolve)):
        return books.source(lib,bid)

    @router.post("/books/{bid}/copy")
    def copy(bid:str, expected:int, lib=Depends(resolve)):
        return lib.copy_source(bid,expected)

    @router.get("/books/{bid}/{n}")
    def state(bid:str,n:int, lib=Depends(resolve)):
        return lib.state(bid,n)

    @router.get("/books/{bid}/{n}/image")
    def image(bid:str,n:int, lib=Depends(resolve)):
        return FileResponse(lib.render(bid,n))

    @router.post("/books/{bid}/{n}/detect")
    def detect(bid:str,n:int, lib=Depends(resolve)):
        return lib.detect(bid,n)

    @router.put("/books/{bid}/{n}")
    def save(bid:str,n:int,edit:PageEdit, lib=Depends(resolve)):
        return lib.save(bid,n,edit)

    @router.post("/books/{bid}/{n}/shots")
    def shots(bid:str,n:int,body:Transfer, lib=Depends(resolve)):
        return lib.transfer(bid,n,body)
    return router
