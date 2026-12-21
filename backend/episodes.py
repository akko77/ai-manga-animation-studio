"""Per-project episode plans reference pages and scenes without copying content."""
import json
from uuid import uuid4

from fastapi import HTTPException
from pydantic import Field

from .store import StrictModel, Studio


class Page(StrictModel):
    book: str
    page: int = Field(ge=1)


class Plan(StrictModel):
    name: str = Field(default="", max_length=80)
    pages: list[Page]
    scenes: list[str]
    expected: int = Field(ge=0)


class Assignment(StrictModel):
    id: str
    expected: int = Field(ge=0)


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS episode(
        number INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT UNIQUE NOT NULL,
        revision INTEGER NOT NULL, name TEXT, pages TEXT, scenes TEXT)""")


def decode(row):
    number,eid,rev,name,pages,scenes = row
    return dict(number=number,id=eid,revision=rev,name=name,
                pages=json.loads(pages),scenes=json.loads(scenes))


def listing(db):
    return [decode(row) for row in db.execute("SELECT * FROM episode ORDER BY number")]


def current(db, eid, expected):
    row = db.execute("SELECT revision,scenes FROM episode WHERE id=?", (eid,)).fetchone()
    if not row:
        raise HTTPException(404, "本项目没有该剧集，请重新打开剧集规划")
    Studio.check(row[0], expected)
    return json.loads(row[1])


def save(store, plan, eid=None):
    with store.transaction(True) as db:
        previous = current(db,eid,plan.expected) if eid else []
        if not eid:
            Studio.check(0,plan.expected)
        limits = dict(db.execute("SELECT id,pages FROM book"))
        pages = dict.fromkeys((p.book,p.page) for p in plan.pages)
        if any(page > limits.get(book,0) for book,page in pages):
            raise HTTPException(422,"所选书籍不存在或页码超出范围")
        scenes = list(dict.fromkeys(plan.scenes))
        # Already assigned scenes retain their place while in the recycle bin.
        for scene in set(scenes)-set(previous):
            Studio.current(db,scene)
        args = (plan.name,json.dumps([dict(book=b,page=n) for b,n in pages]),json.dumps(scenes))
        if eid:
            db.execute("UPDATE episode SET revision=revision+1,name=?,pages=?,scenes=? WHERE id=?",
                       (*args,eid))
        else:
            eid = uuid4().hex
            db.execute("INSERT INTO episode(name,pages,scenes,id,revision) VALUES (?,?,?,?,1)",
                       (*args,eid))
        return decode(db.execute("SELECT * FROM episode WHERE id=?",(eid,)).fetchone())


def remove(store, eid, expected):
    with store.transaction(True) as db:
        current(db,eid,expected)
        db.execute("DELETE FROM episode WHERE id=?", (eid,))
    return {"id":eid}


def attach(db, assignment, scene):
    scenes = current(db,assignment.id,assignment.expected)
    scenes.append(scene)
    db.execute("UPDATE episode SET revision=revision+1,scenes=? WHERE id=?",
               (json.dumps(scenes),assignment.id))
