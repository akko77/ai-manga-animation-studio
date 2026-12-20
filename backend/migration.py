"""Read legacy files only during an explicit migration or preview."""
import json
import re
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import HTTPException
from PIL import Image

from .library import Library, digest, fingerprint
from .store import Studio

TABLES = ("scene","shot","history","snapshot","book","page_edit","source_history",
          "scene_title","reading_pair","reading_bookmark")


def readonly(path):
    return closing(sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True))


def check(db):
    if db.execute("pragma integrity_check").fetchone()[0] != "ok" or db.execute(
            "pragma foreign_key_check").fetchone():
        raise HTTPException(409,"工作库完整性校验失败，未切换项目")


def counts(db):
    names = {n for n, in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    return {t:db.execute("SELECT count(*) FROM "+t).fetchone()[0] for t in TABLES if t in names}


def preview(home):
    source = home/"studio.sqlite3"
    if not source.is_file():
        raise HTTPException(404,"未找到旧工作库")
    with readonly(source) as db:
        version = db.execute("pragma user_version").fetchone()[0]
        if version not in (1,2,3,4):
            raise HTTPException(409,"旧工作库版本不支持")
        report = dict(counts=counts(db),version=version,missing=[])
        if "book" in report["counts"]:
            for title,files in db.execute("SELECT title,files FROM book"):
                for item in json.loads(files):
                    p = Path(item["path"])
                    if not p.is_file() or fingerprint(p)!=item["stamp"]:
                        report["missing"].append(f"{title} · {item['name']}")
    report["size"] = source.stat().st_size + sum(p.stat().st_size
        for name in ("sources","pages","crops") for p in (home/name).glob("*") if p.is_file())
    return report


def copy_checked(src, dest):
    shutil.copy2(src,dest)
    if digest(src)!=digest(dest):
        raise HTTPException(409,"复制校验未通过，请检查可用空间和原件")


def migrate(home, folder, config, root):
    report = preview(home)
    if shutil.disk_usage(folder).free < report["size"]:
        raise HTTPException(409,"目标磁盘空间不足")
    backup = folder/"backups"/"before-migration.sqlite3"
    backup.parent.mkdir()
    with readonly(home/"studio.sqlite3") as src, closing(sqlite3.connect(backup)) as dest:
        src.backup(dest)
        check(dest)
        report["counts"] = counts(dest)
    db_path = folder/"project.sqlite3"
    copy_checked(backup,db_path)
    lib = Library(Studio(db_path),config,project=True)
    lib.library = root
    for old,new in (("sources",lib.sources),("pages",lib.cache),("crops",lib.crops)):
        for file in (home/old).glob("*"):
            if file.is_file() and not file.is_symlink() and file.suffix!=".part":
                copy_checked(file,new/file.name)
    missing = []
    with lib.store.transaction(True) as db, readonly(backup) as previous:
        for table,number in report["counts"].items():
            columns = ",".join(row[1] for row in previous.execute("PRAGMA table_info("+table+")"))
            sql = f"SELECT {columns} FROM {table} ORDER BY rowid"
            if db.execute(sql).fetchall()!=previous.execute(sql).fetchall():
                raise HTTPException(409,"旧数据核对失败 · "+table)
        for bid,title,files in db.execute("SELECT id,title,files FROM book").fetchall():
            items = json.loads(files)
            for item in items:
                path = Path(item["path"]).resolve()
                managed = path.is_relative_to((home/"sources").resolve())
                if managed:
                    name = path.name
                elif root and path.is_relative_to(root):
                    name = path.relative_to(root).as_posix()
                else:
                    name = ""
                item.update(path=name,external=not managed)
                if not lib.available(item):
                    missing.append(f"{title} · {item['name']}")
            db.execute("UPDATE book SET files=? WHERE id=?",(json.dumps(items),bid))
        media = home/"media.local.json"
        mapping = json.loads(media.read_text(encoding="utf-8-sig")) if media.is_file() else {}
        images = folder/"images"
        images.mkdir()
        keys = set()
        for table in ("shot","source_history"):
            for sid,content in db.execute("SELECT "+("id" if table=="shot" else "shot")+",content FROM "+table):
                card = json.loads(content)
                if card.get("crop"):
                    token = card["crop"]
                    if not re.fullmatch("[0-9a-f]{64}",token) or not (lib.crops/(token+".png")).is_file():
                        missing.append("镜头裁切 "+sid)
                elif not card.get("book"):
                    keys.update((sid,"p"+str(card.get("page"))))
        for key in sorted(keys):
            if not re.fullmatch(r"[\w-]+",key):
                continue
            path = home/mapping.get(key,f"images/{key}.jpg")
            if not path.is_file() or path.suffix.lower() not in (".jpg",".jpeg",".png",".webp"):
                missing.append("旧版预览 "+key)
                continue
            copy_checked(path,images/(key+path.suffix.lower()))
        check(db)
    for group in (lib.cache,lib.crops,images):
        first = next(group.glob("*"),None)
        if first:
            with Image.open(first) as image:
                image.verify()
    report["missing"] = sorted(set(missing))
    report["cached"] = len(list(lib.cache.glob("*.png")))
    return report
