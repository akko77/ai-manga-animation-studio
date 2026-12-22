"""Project dialogue: preserve source text separately from editable performance lines."""
import json
import re
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ConfigDict, Field

from . import books, comparison
from .episodes import Page
from .scene_names import scene_list
from .store import StrictModel, Studio


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS dialogue_source(
        id TEXT PRIMARY KEY, name TEXT, raw TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS dialogue(
        id TEXT PRIMARY KEY, revision INTEGER, position INTEGER, archived INTEGER,
        role TEXT REFERENCES catalog_item(id), body TEXT NOT NULL,
        source TEXT REFERENCES dialogue_source(id), first INTEGER, last INTEGER)""")
    db.execute("""CREATE TABLE IF NOT EXISTS dialogue_history(
        line TEXT REFERENCES dialogue(id), revision INTEGER, body TEXT,
        PRIMARY KEY(line,revision))""")


class Text(StrictModel):
    language: str = Field("", max_length=40)
    text: str = Field(min_length=1, max_length=12000)


class Line(Text):
    kind: Literal["对白","独白","旁白","音效","待整理"] = "对白"
    role: str = ""
    speaker: str = Field("", max_length=100)
    offscreen: bool = False
    emotion: str = Field("", max_length=200)
    note: str = Field("", max_length=3000)
    subtitle: str = Field("", max_length=12000)
    translations: list[Text] = Field(default_factory=list)
    pages: list[Page] = Field(default_factory=list)
    shots: list[str] = Field(default_factory=list)


class Edit(StrictModel):
    id: str = ""
    expected: int = Field(ge=0)
    line: Line
    archived: bool = False
    move: int | None = Field(None, ge=1)


class Script(StrictModel):
    model_config = ConfigDict(str_strip_whitespace=False)
    name: str = Field("粘贴台本", max_length=300)
    raw: str = Field(min_length=1, max_length=1_000_000)
    first: str = Field("中文", max_length=40)
    second: str = Field("日语", max_length=40)
    useSecond: bool = True
    paired: bool = True


HEADER = re.compile(r"([^：:\[\]【】]{1,100}?)(?:\s*[\[【]([^\]】]{1,200})[\]】])?\s*[：:]\s*(.+)")


def parse(script):
    rows = re.split(r"\r\n?|\n", script.raw)
    result = []
    i = 0
    while i < len(rows):
        start = i+1
        raw = rows[i].lstrip("\ufeff").strip()
        i += 1
        if not raw:
            continue
        if len(raw) > 12000:
            raise HTTPException(422, f"第 {start} 行过长，请拆成多行后导入")
        match = HEADER.fullmatch(raw)
        if not match:
            line = Line(kind="待整理", text=raw)
        else:
            speaker, emotion, text = match.groups()
            variants = [Text(language=script.first, text=text)]
            if i < len(rows):
                other = rows[i].strip()
                if other.startswith(">") or (script.paired and not emotion and not HEADER.fullmatch(other)):
                    other = other.removeprefix(">").strip()
                    if other:
                        if len(other) > 12000:
                            raise HTTPException(422, f"第 {i+1} 行过长，请拆成多行后导入")
                        variants.append(Text(language=script.second, text=other))
                        i += 1
            main = variants.pop(-1 if script.useSecond else 0)
            line = Line(**main.model_dump(), speaker=speaker, emotion=emotion or "", translations=variants)
        result.append(dict(first=start, last=i, line=line))
    if not result:
        raise HTTPException(422, "台本没有可导入的文字")
    return result


def insert(db, line, position, source=None, first=None, last=None):
    uid = uuid4().hex
    db.execute("INSERT INTO dialogue VALUES (?,1,?,0,?,?,?,?,?)",
               (uid, position, line.role or None, line.model_dump_json(), source, first, last))
    return uid


def save(store, edit):
    line = edit.line
    with store.transaction(True) as db:
        old = None
        if edit.id:
            old = db.execute("SELECT revision,body,position,archived FROM dialogue WHERE id=?",
                             (edit.id,)).fetchone()
            if not old:
                raise HTTPException(404, "本项目中找不到该句")
        Studio.check(old[0] if old else 0, edit.expected)
        if line.role and (line.speaker or not db.execute(
                "SELECT 1 FROM catalog_item WHERE id=? AND kind='角色'", (line.role,)).fetchone()):
            raise HTTPException(422, "请选择项目中的角色，或单独填写发声者")
        for p in line.pages:
            if p.book == "sample":
                if p.page not in comparison.preview_pages(db):
                    raise HTTPException(422, "示例页不存在")
            else:
                comparison.check_page(db, p.book, p.page)
        existing = json.loads(old[1])["shots"] if old else []
        for sid in set(line.shots)-set(existing):
            if not db.execute("""SELECT 1 FROM shot s WHERE id=? AND NOT EXISTS
                    (SELECT 1 FROM recycle WHERE scene=s.scene AND sid IN ('',s.id))""",(sid,)).fetchone():
                raise HTTPException(422, "镜头不存在或已被移入回收站")
        line.shots = list(dict.fromkeys(line.shots))
        line.pages = list({(p.book,p.page):p for p in line.pages}.values())
        count = db.execute("SELECT count(*) FROM dialogue WHERE archived=0").fetchone()[0]
        if not old:
            if edit.archived:
                raise HTTPException(422, "新台词不能直接归档")
            uid = insert(db, line, count+1)
            position = count+1
        else:
            uid = edit.id
            position = count+1 if old[3] else old[2]
            db.execute("INSERT INTO dialogue_history VALUES (?,?,?)", (uid,old[0],old[1]))
            db.execute("""UPDATE dialogue SET revision=revision+1,role=?,body=?,archived=? WHERE id=?""",
                       (line.role or None,line.model_dump_json(),edit.archived,uid))
        total = count + int(not old or old[3])
        target = total if edit.archived else edit.move or position
        if target > total:
            raise HTTPException(422, "台本序号超出范围")
        if target != position:
            db.execute("""UPDATE dialogue SET position=position+? WHERE archived=0 AND id!=?
                          AND position BETWEEN ? AND ?""",
                       (1 if target < position else -1, uid, min(position,target), max(position,target)))
        db.execute("UPDATE dialogue SET position=? WHERE id=?", (None if edit.archived else target, uid))
    return {"id": uid}


def context(db):
    titles = {s["id"]:s["title"] for s in scene_list(db)}
    shots = []
    cards = {sid:(book or ("sample" if page else ""),page) for sid,book,page in db.execute(
        "SELECT id,json_extract(content,'$.book'),json_extract(content,'$.page') FROM shot")}
    for scene, body in db.execute("SELECT id,body FROM scene"):
        if scene in titles:
            for n, shot in enumerate(json.loads(body)["shots"],1):
                sid = shot["id"]
                book, page = cards[sid]
                shots.append(dict(id=sid,book=book,page=page,title=f"{titles[scene]} · 镜头 {n:02}"))
    roles = [dict(id=uid,name=name) for uid,name in db.execute(
        "SELECT id,name FROM catalog_item WHERE kind='角色' ORDER BY name")]
    return dict(roles=roles, shots=shots, books=books.listing(db), sample=comparison.preview_pages(db))


def routes(resolve):
    api = APIRouter(prefix="/lines")

    @api.get("")
    def listing(lib=Depends(resolve)):
        with lib.store.transaction() as db:
            rows = db.execute("""SELECT d.id,revision,position,archived,body,s.name,first,last
                FROM dialogue d LEFT JOIN dialogue_source s ON s.id=d.source
                ORDER BY archived,position,d.rowid""")
            items = [dict(id=uid,revision=rev,position=pos,archived=bool(archived),
                          line=json.loads(body),source=name,first=first,last=last)
                     for uid,rev,pos,archived,body,name,first,last in rows]
            return dict(items=items, **context(db))

    @api.post("")
    def edit(body: Edit, lib=Depends(resolve)):
        return save(lib.store, body)

    @api.get("/{uid}/history")
    def history(uid: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            row = db.execute("""SELECT raw FROM dialogue d LEFT JOIN dialogue_source s ON d.source=s.id
                             WHERE d.id=?""", (uid,)).fetchone()
            if not row:
                raise HTTPException(404, "未找到台词")
            versions = [dict(revision=r,line=json.loads(body)) for r,body in db.execute(
                "SELECT revision,body FROM dialogue_history WHERE line=? ORDER BY revision DESC", (uid,))]
            return dict(raw=row[0],versions=versions)

    @api.post("/preview")
    def preview(body: Script, lib=Depends(resolve)):
        return parse(body)

    @api.post("/import")
    def ingest(body: Script, lib=Depends(resolve)):
        parsed = parse(body)
        source = uuid4().hex
        with lib.store.transaction(True) as db:
            db.execute("INSERT INTO dialogue_source VALUES (?,?,?)", (source,body.name,body.raw))
            start = db.execute("SELECT count(*) FROM dialogue WHERE archived=0").fetchone()[0]
            ids = [insert(db, position=i, source=source, **item) for i,item in enumerate(parsed,start+1)]
        return {"id":ids[0], "count":len(ids)}

    return api
