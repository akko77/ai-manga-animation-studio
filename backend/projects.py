"""Local project registry. The open project is a request parameter, never server state."""
import base64
import io
import json
import re
import sqlite3
import subprocess
import sys
import threading
import time
from contextlib import closing, contextmanager
from pathlib import Path

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from PIL import Image, ImageOps
from pydantic import Field

from . import migration
from .library import Library, key
from .store import Studio, StrictModel


class Settings(StrictModel):
    name: str = Field(min_length=1,max_length=80)
    description: str = Field(default="",max_length=500)
    library: str = ""
    cover: str | None = Field(default=None,max_length=12_000_000)


class Creation(Settings):
    parent: str = ""


class Open(StrictModel):
    path: str
    expected: str = ""
    confirm: bool = False


def folder(value):
    path = Path(value.strip().strip('"'))
    if path.name=="project.json" and path.is_file():
        path=path.parent
    if not path.is_absolute() or not path.is_dir():
        raise HTTPException(422,"请填写已有文件夹的完整路径")
    return path.resolve()


def metadata(root):
    path=root/"project.json"
    dbfile=root/"project.sqlite3"
    if not path.is_file() or not dbfile.is_file():
        raise HTTPException(404,"项目文件缺失或已移动，请重新定位项目目录")
    for leaf in ("project.json","project.sqlite3","images","sources","crops","cache","cover.jpg"):
        if (root/leaf).resolve().parent!=root:
            raise HTTPException(409,"项目目录包含无效链接")
    data=json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(data,dict) or data.get("format")!=1 or not re.fullmatch(
            "[0-9a-f]{32}",str(data.get("id"))) or not isinstance(data.get("name"),str) or data.get("kind") not in ("normal","legacy","demo"):
        raise HTTPException(409,"无法识别项目清单或版本")
    with migration.readonly(dbfile) as db:
        if db.execute("pragma user_version").fetchone()[0]!=4 or db.execute(
                "SELECT id FROM project_identity").fetchall()!=[(data["id"],)]:
            raise HTTPException(409,"数据库版本或项目身份不一致")
    return data


def write_info(root,data):
    tmp=root/(key()+".tmp")
    tmp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    tmp.replace(root/"project.json")


def cover_image(value):
    if not value:
        return None
    try:
        raw=base64.b64decode(value.split(",")[-1],validate=True)
        with Image.open(io.BytesIO(raw),formats=["JPEG","PNG","WEBP"]) as im:
            if im.width*im.height>40_000_000:
                raise ValueError()
            im.thumbnail((900,600))
            out=io.BytesIO()
            ImageOps.exif_transpose(im).convert("RGB").save(out,"JPEG",quality=90)
            return out.getvalue()
    except (OSError,ValueError,Image.DecompressionBombError) as exc:
        raise HTTPException(422,"封面请使用有效的 JPG、PNG 或 WebP 图片") from exc


def save_cover(root,raw):
    if raw:
        tmp=root/(key()+".tmp")
        tmp.write_bytes(raw)
        tmp.replace(root/"cover.jpg")


class Projects:
    def __init__(self,home,config):
        self.home=home.resolve()
        self.config=config
        self.default=self.home/"projects"
        self.default.mkdir(parents=True,exist_ok=True)
        self.lock=threading.RLock()
        self.loaded={}
        with self.index() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS recent(
                id TEXT PRIMARY KEY, path TEXT UNIQUE, name TEXT, library TEXT,
                opened INTEGER, visible INTEGER, kind TEXT)""")
            db.execute("""CREATE TABLE IF NOT EXISTS origin(
                project TEXT, token TEXT, path TEXT, PRIMARY KEY(project,token), UNIQUE(project,path))""")

    @contextmanager
    def index(self):
        with closing(sqlite3.connect(self.home/"projects.sqlite3")) as db, db:
            db.row_factory=sqlite3.Row
            yield db

    def old_root(self):
        if self.config.is_file():
            value=json.loads(self.config.read_text(encoding="utf-8-sig")).get("library")
            if value:
                return (self.config.parent/value).resolve()
        return None

    def row(self,pid):
        with self.index() as db:
            row=db.execute("SELECT * FROM recent WHERE id=?",(pid,)).fetchone()
        if not row:
            raise HTTPException(404,"项目尚未登记，请从项目中心打开")
        return row

    def info(self,row,details=False):
        root=Path(row["path"])
        result=dict(row)
        result.update(available=False,cover=False)
        try:
            data=metadata(root)
            if data["id"]!=row["id"]:
                raise HTTPException(409,"目录中的项目已改变，请重新选择")
            with migration.readonly(root/"project.sqlite3") as db:
                result.update({t:db.execute("SELECT count(*) FROM "+t).fetchone()[0]
                               for t in ("book","scene","shot")})
            result.update(name=data["name"],description=data.get("description",""),
                          cover=data.get("cover",False) and (root/"cover.jpg").is_file(),
                          available=True)
        except (HTTPException,OSError,ValueError,sqlite3.Error):
            if details:
                raise
        return result

    def recent(self):
        with self.index() as db:
            rows=db.execute("SELECT * FROM recent WHERE visible=1 ORDER BY opened DESC").fetchall()
        return [self.info(r) for r in rows]

    def register(self,root,data,library):
        pid=data["id"]
        with self.index() as db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT * FROM recent WHERE id=?",(pid,)).fetchone()
            if old and Path(old["path"])!=root and Path(old["path"]).exists():
                raise HTTPException(409,"相同项目 ID 已在另一目录登记，请打开原目录或移走失效副本")
            with migration.readonly(root/"project.sqlite3") as project:
                migration.check(project)
                if len(migration.counts(project))!=len(migration.TABLES):
                    raise HTTPException(409,"项目数据库结构不完整")
            if library is None:
                library=old["library"] if old else ""
            db.execute("""INSERT INTO recent VALUES (?,?,?,?,?,1,?)
                ON CONFLICT(id) DO UPDATE SET path=excluded.path,name=excluded.name,
                library=excluded.library,opened=excluded.opened,visible=1""",
                (pid,str(root),data["name"],str(library),int(time.time()*1000),data["kind"]))
            self.loaded.pop(pid,None)
        return self.info(self.row(pid),True)

    def create(self,body,kind="normal"):
        with self.lock:
            parent=folder(body.parent) if body.parent else self.default
            library=folder(body.library) if body.library else ""
            raw=cover_image(body.cover)
            pid=key()
            label=re.sub(r'[\\/:*?"<>|\x00-\x1f]',"_",body.name).strip(" .") or "Project"
            root=parent/(label+"-"+pid[:8])
            if kind=="legacy":
                library=self.old_root() or ""
                migration.preview(self.home)
            root.mkdir(exist_ok=False)
            data=dict(format=1,id=pid,name=body.name,description=body.description,
                      cover=bool(raw),kind=kind)
            if kind=="legacy":
                data["review"]=migration.migrate(self.home,root,self.config,library or None)
            else:
                Library(Studio(root/"project.sqlite3",demo=kind=="demo"),self.config,project=True)
            with closing(sqlite3.connect(root/"project.sqlite3")) as db, db:
                db.execute("CREATE TABLE project_identity(id TEXT PRIMARY KEY)")
                db.execute("INSERT INTO project_identity VALUES (?)",(pid,))
            save_cover(root,raw)
            write_info(root,data)
            if kind=="legacy":
                return dict(path=str(root),**data)
            return self.register(root,data,library)

    def open(self,body):
        with self.lock:
            root=folder(body.path)
            data=metadata(root)
            if body.expected and data["id"]!=body.expected:
                raise HTTPException(409,"所选目录与原项目 ID 不同")
            library=None
            if "review" in data:
                if not body.confirm or body.expected!=data["id"]:
                    return dict(path=str(root),**data)
                library=self.old_root() or ""
                result=self.register(root,data,library)
                data.pop("review")
                write_info(root,data)
                return result
            return self.register(root,data,library)

    def resolve(self,pid:str):
        with self.lock:
            row=self.row(pid)
            root=Path(row["path"])
            data=metadata(root)
            if data["id"]!=pid or "review" in data:
                raise HTTPException(409,"项目身份已改变，请重新打开")
            cached=self.loaded.get(pid)
            path=Path(row["library"]) if row["library"] else None
            if not cached or cached.base!=root or cached.library!=path:
                cached=Library(Studio(root/"project.sqlite3"),self.config,project=True)
                cached.library=path
                with self.index() as db:
                    cached.origins={token:Path(p) for token,p in db.execute(
                        "SELECT token,path FROM origin WHERE project=?",(pid,))}
                self.loaded[pid]=cached
            return cached

    def pick(self, pid, directory, target, expected):
        lib = self.resolve(pid)
        selected = browse(directory)
        if not selected:
            return None
        path = Path(selected).resolve(strict=True)
        if path.is_dir() != directory or path.is_relative_to(lib.base.resolve()):
            raise HTTPException(422,"请选择项目目录以外的原件")
        with self.index() as db:
            db.execute("INSERT OR IGNORE INTO origin VALUES (?,?,?)", (pid,key(),str(path)))
            token = db.execute("SELECT token FROM origin WHERE project=? AND path=?",
                               (pid,str(path))).fetchone()[0]
        lib.origins[token] = path
        return lib.pick(token,target,expected)

    def edit(self,pid,body):
        with self.lock:
            root=self.resolve(pid).base
            data=metadata(root)
            library=self.row(pid)["library"]
            if library!=body.library:
                library=folder(body.library) if body.library else ""
            if body.cover is not None:
                save_cover(root,cover_image(body.cover))
                data["cover"]=bool(body.cover)
            data.update(name=body.name,description=body.description)
            write_info(root,data)
            return self.register(root,data,library)


def browse(directory):
    # Keep the native chooser on its own main thread. Paths come only from this dialog.
    code = """import tkinter as tk
from tkinter.filedialog import askdirectory, askopenfilename
import sys
root=tk.Tk()
root.withdraw()
root.attributes('-topmost',True)
print(askdirectory(parent=root,mustexist=True) if sys.argv[1]=='dir' else
      askopenfilename(parent=root,filetypes=[("漫画", "*.pdf *.mobi *.jpg *.jpeg *.png *.webp *.bmp")]))
root.destroy()"""
    try:
        result = subprocess.run([sys.executable,"-I","-X","utf8","-c",code,"dir" if directory else "file"],
                                capture_output=True,check=True,timeout=180)
        return result.stdout.decode("utf-8").strip()
    except (OSError,subprocess.SubprocessError) as exc:
        raise HTTPException(503,"系统选择窗口不可用，请输入目录或使用浏览器导入副本") from exc


def routes(projects):
    router=APIRouter(prefix="/api/projects")

    @router.get("")
    def index():
        return dict(items=projects.recent(),parent=str(projects.default),
                    legacy=(projects.home/"studio.sqlite3").is_file())

    @router.post("")
    def create(body:Creation):
        return projects.create(body)

    @router.post("/open")
    def open_path(body:Open):
        return projects.open(body)

    @router.post("/demo")
    def demo():
        with projects.lock:
            for item in projects.recent():
                if item["kind"]=="demo" and item["available"]:
                    return item
            return projects.create(Creation(name="示例项目"),"demo")

    @router.get("/legacy")
    def preview():
        return migration.preview(projects.home)

    @router.post("/legacy")
    def prepare(body:Creation):
        return projects.create(body,"legacy")

    @router.post("/browse")
    def directory():
        return {"path":browse(True)}

    @router.post("/{pid}/enter")
    def enter(pid:str):
        with projects.lock:
            row=projects.row(pid)
            item=projects.info(row,True)
            projects.resolve(pid)
            with projects.index() as db:
                db.execute("UPDATE recent SET opened=?,visible=1 WHERE id=?",(int(time.time()*1000),pid))
            return item

    @router.get("/{pid}/cover")
    def cover(pid:str):
        root=projects.resolve(pid).base
        if not metadata(root).get("cover") or not (root/"cover.jpg").is_file():
            raise HTTPException(404,"没有封面")
        return FileResponse(root/"cover.jpg")

    @router.patch("/{pid}")
    def edit(pid:str,body:Settings):
        return projects.edit(pid,body)

    @router.delete("/{pid}")
    def forget(pid:str):
        with projects.index() as db:
            db.execute("UPDATE recent SET visible=0 WHERE id=?",(pid,))
        return {"removed":True}

    return router
