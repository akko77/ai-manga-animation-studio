"""Optional per-book details; edition changes never rewrite a page or shot."""
import json
from typing import Literal

from fastapi import HTTPException
from pydantic import Field

from .store import StrictModel, Studio


class Details(StrictModel):
    volume: str = Field("", max_length=60)
    chapter: str = Field("", max_length=60)
    edition: str = Field("", max_length=80)
    language: str = Field("", max_length=60)
    direction: Literal["", "rtl", "ltr"] = ""
    tags: str = Field("", max_length=300)


class Update(Details):
    expected: int = Field(ge=0)
    title: str = Field(min_length=1, max_length=300)


def listing(db):
    rows = db.execute("""
        SELECT b.id,title,pages,kind,coalesce(i.revision,0),i.body,
               json_extract(b.files,'$[0].external')
        FROM book b LEFT JOIN book_info i ON i.id=b.id ORDER BY b.rowid DESC""")
    return [dict(id=k, title=t, pages=p, kind=f, revision=r, external=bool(external),
                 **(json.loads(data) if data else Details().model_dump()))
            for k,t,p,f,r,data,external in rows]


def get(db, bid):
    row = db.execute("""SELECT b.files,b.digest,coalesce(i.revision,0),i.body
                      FROM book b LEFT JOIN book_info i ON i.id=b.id WHERE b.id=?""", (bid,)).fetchone()
    if not row:
        raise HTTPException(404, "本项目未找到这本书")
    return json.loads(row[0]), row[1], row[2], row[3]


def update(store, bid, body):
    with store.transaction(True) as db:
        _, _, rev, _ = get(db, bid)
        Studio.check(rev, body.expected)
        db.execute("UPDATE book SET title=? WHERE id=?", (body.title, bid))
        db.execute("INSERT OR REPLACE INTO book_info VALUES (?,?,?)",
                   (bid, rev+1, body.model_dump_json(exclude={"expected","title"})))
        return {"revision":rev+1}


def check_source(db, bid, expected, ident):
    _, original, rev, _ = get(db, bid)
    Studio.check(rev, expected)
    if ident != original:
        raise HTTPException(422, "文件内容或图片顺序与原书不一致，未更换来源。其他版本请单独导入。")


def source(lib, bid):
    with lib.store.transaction() as db:
        files, _, rev, _ = get(db, bid)
    item = files[0]
    path = lib.file_path(item)
    missing = [f["name"] for f in files if not lib.available(f)]
    return dict(revision=rev, external=bool(item.get("external")), name=item["name"],
                path=str(path or ""), count=len(files), missing=len(missing),
                firstMissing=missing[0] if missing else "")
