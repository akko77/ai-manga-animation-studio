"""Reading-only relationships. No dependency on shot selection or panel edits."""
from uuid import uuid4

from fastapi import Depends, APIRouter, HTTPException
from pydantic import Field

from .store import StrictModel


def create_tables(db):
    db.execute("""CREATE TABLE reading_pair(
        owner TEXT, page INTEGER, reference TEXT REFERENCES book(id), target INTEGER,
        UNIQUE(owner,page,reference,target))""")
    db.execute("""CREATE TABLE reading_bookmark(
        id TEXT PRIMARY KEY, reference TEXT REFERENCES book(id), target INTEGER,
        label TEXT, note TEXT, zoom REAL, x REAL, y REAL)""")


class Pair(StrictModel):
    owner: str
    page: int = Field(ge=1)
    reference: str
    target: int = Field(ge=1)
    linked: bool
    category: str = Field(default="", max_length=60)
    note: str = Field(default="", max_length=1000)


class Mark(StrictModel):
    reference: str
    target: int = Field(ge=1)
    label: str = Field(default="", max_length=80)
    note: str = Field(default="", max_length=1000)
    zoom: float = Field(ge=1, le=6)
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


def check_page(db, book, page):
    if not db.execute("SELECT 1 FROM book WHERE id=? AND pages>=?",(book,page)).fetchone():
        raise HTTPException(404, "未找到对应卷页")


def preview_pages(db):
    return [p for p, in db.execute("""SELECT DISTINCT json_extract(content,'$.page') FROM shot
            WHERE json_extract(content,'$.book') IS NULL ORDER BY 1""") if isinstance(p,int) and p>0]


def link(store, pair):
    with store.transaction(True) as db:
        if pair.owner == "sample":
            if pair.page not in preview_pages(db):
                raise HTTPException(404, "示例页不可用")
        else:
            check_page(db,pair.owner,pair.page)
        check_page(db,pair.reference,pair.target)
        args=(pair.owner,pair.page,pair.reference,pair.target)
        if pair.linked:
            db.execute("""INSERT INTO reading_pair(owner,page,reference,target,category,note)
                       VALUES (?,?,?,?,?,?) ON CONFLICT(owner,page,reference,target)
                       DO UPDATE SET category=CASE WHEN ? THEN excluded.category ELSE category END,
                                     note=CASE WHEN ? THEN excluded.note ELSE note END""",
                       (*args,pair.category,pair.note,"category" in pair.model_fields_set,
                        "note" in pair.model_fields_set))
        else:
            db.execute("""DELETE FROM reading_pair WHERE owner=? AND page=?
                       AND reference=? AND target=?""",args)


def save_mark(store, mark):
    with store.transaction(True) as db:
        check_page(db,mark.reference,mark.target)
        uid=uuid4().hex
        db.execute("INSERT INTO reading_bookmark VALUES (?,?,?,?,?,?,?,?)",
                   (uid,mark.reference,mark.target,mark.label,mark.note,mark.zoom,mark.x,mark.y))
        return uid


def list_reading(store):
    with store.transaction() as db:
        pairs=[dict(owner=a,page=b,reference=c,target=d,category=k,note=n) for a,b,c,d,k,n in
               db.execute("""SELECT owner,page,reference,target,category,note
                             FROM reading_pair ORDER BY rowid DESC""")]
        marks=[dict(id=i,reference=r,target=t,label=l,note=n,zoom=z,x=x,y=y)
               for i,r,t,l,n,z,x,y in db.execute("SELECT * FROM reading_bookmark ORDER BY rowid DESC")]
        return dict(pairs=pairs,marks=marks)


def routes(resolve):
    router=APIRouter(prefix="/reading")

    @router.get("")
    def index(lib=Depends(resolve)):
        store=lib.store
        return list_reading(store)

    @router.put("/pair")
    def update(body:Pair, lib=Depends(resolve)):
        store=lib.store
        link(store,body)
        return list_reading(store)

    @router.post("/marks")
    def add(body:Mark, lib=Depends(resolve)):
        store=lib.store
        save_mark(store,body)
        return list_reading(store)

    @router.delete("/marks/{uid}")
    def remove(uid:str, lib=Depends(resolve)):
        store=lib.store
        with store.transaction(True) as db:
            db.execute("DELETE FROM reading_bookmark WHERE id=?",(uid,))
        return list_reading(store)
    return router
