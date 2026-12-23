"""Append-only prompt versions, per-shot selections and reusable project text."""
import json
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import ConfigDict, Field, field_validator

from .store import StrictModel, Studio


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS prompt_track(
        sid TEXT PRIMARY KEY REFERENCES shot(id), revision INTEGER, picks TEXT)""")
    db.execute("""CREATE TABLE IF NOT EXISTS prompt_version(
        id TEXT PRIMARY KEY, sid TEXT REFERENCES shot(id), number INTEGER,
        parent TEXT REFERENCES prompt_version(id), name TEXT, mode TEXT, source TEXT,
        text TEXT NOT NULL, created TEXT DEFAULT CURRENT_TIMESTAMP, archived INTEGER DEFAULT 0,
        UNIQUE(sid, number))""")
    db.execute("""CREATE TABLE IF NOT EXISTS prompt_template(
        id TEXT PRIMARY KEY, revision INTEGER, name TEXT, text TEXT NOT NULL,
        kind TEXT NOT NULL DEFAULT '镜头正文')""")
    if "kind" not in {row[1] for row in db.execute("PRAGMA table_info(prompt_template)")}:
        db.execute("ALTER TABLE prompt_template ADD COLUMN kind TEXT NOT NULL DEFAULT '镜头正文'")
    db.execute("""CREATE TABLE IF NOT EXISTS prompt_import(
        id TEXT PRIMARY KEY, raw TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS prompt_origin(
        version TEXT PRIMARY KEY REFERENCES prompt_version(id),
        origin TEXT NOT NULL REFERENCES prompt_import(id))""")


class Content(StrictModel):
    model_config = ConfigDict(str_strip_whitespace=False)
    expected: int = Field(ge=0)
    name: str = Field(default="", max_length=100)
    text: str = Field(min_length=1, max_length=200000)

    @field_validator("text")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("正文不能为空")
        return value


class Draft(Content):
    kind: Literal["save"]
    parent: str = ""
    mode: Literal["客观描述", "主动创作", "自由编辑"] = "自由编辑"
    source: Literal["手写", "粘贴回稿", "改稿"] = "手写"


class Selection(StrictModel):
    kind: Literal["pick"]
    expected: int
    version: str
    model: str = Field(max_length=100)


class Archive(StrictModel):
    kind: Literal["archive"]
    expected: int
    version: str = Field(min_length=1)
    archived: bool


class Template(Content):
    id: str = ""
    kind: Literal["镜头正文","通用段","每镜结尾"] = "镜头正文"


class Imported(Content):
    sid: str


class Choice(StrictModel):
    sid: str
    expected: int
    version: str = Field(min_length=1)


class Paste(StrictModel):
    model_config = ConfigDict(str_strip_whitespace=False)
    raw: str = Field(min_length=1, max_length=1000000)
    rows: list[Imported] = Field(min_length=1)
    layout: int


class Choose(StrictModel):
    rows: list[Choice] = Field(min_length=1)
    layout: int


def track(db, sid):
    row = db.execute("SELECT revision,picks FROM prompt_track WHERE sid=?", (sid,)).fetchone()
    rev, picks = (row[0],json.loads(row[1])) if row else (0,{})
    rows = db.execute("""SELECT id,number,parent,name,mode,source,text,created,archived,origin
                         FROM prompt_version LEFT JOIN prompt_origin ON version=id
                         WHERE sid=? ORDER BY number DESC""",(sid,))
    versions = [dict(id=uid,number=n,parent=parent,name=name,mode=mode,source=source,
                     text=text,created=created,archived=bool(archived),origin=origin)
                for uid,n,parent,name,mode,source,text,created,archived,origin in rows]
    return dict(revision=rev,picks=picks,versions=versions)


def edit(store, sid, cmd):
    with store.transaction(True) as db:
        if not db.execute("""SELECT 1 FROM shot s WHERE id=? AND NOT EXISTS
                (SELECT 1 FROM recycle WHERE scene=s.scene AND sid IN ('',s.id))""",(sid,)).fetchone():
            raise HTTPException(404,"镜头不存在或已移入回收站")
        return apply_edit(db, sid, cmd)


def apply_edit(db, sid, cmd, origin=None):
    state = track(db,sid)
    Studio.check(state["revision"],cmd.expected)
    picks = state["picks"]
    uid = cmd.parent if isinstance(cmd,Draft) else cmd.version
    if uid:
        version = next((v for v in state["versions"] if v["id"] == uid),None)
        if not version or (version["archived"] and not isinstance(cmd,Archive)):
            raise HTTPException(422,"请选择本镜中可用的版本")
    if isinstance(cmd,Draft):
        uid = uuid4().hex
        db.execute("""INSERT INTO prompt_version(id,sid,number,parent,name,mode,source,text)
                      VALUES (?,?,?,?,?,?,?,?)""",
                   (uid,sid,len(state["versions"])+1,cmd.parent or None,cmd.name.strip(),
                    cmd.mode,cmd.source,cmd.text))
        if origin:
            db.execute("INSERT INTO prompt_origin VALUES (?,?)", (uid,origin))
    elif isinstance(cmd,Selection):
        if uid:
            picks[cmd.model] = uid
        else:
            picks.pop(cmd.model,None)
    else:
        if cmd.archived and uid in picks.values():
            raise HTTPException(409,"该版本仍被采用，请先切换或取消采用")
        db.execute("UPDATE prompt_version SET archived=? WHERE id=? AND sid=?", (cmd.archived,uid,sid))
    db.execute("""INSERT INTO prompt_track VALUES (?,?,?) ON CONFLICT(sid)
               DO UPDATE SET revision=excluded.revision,picks=excluded.picks""",
               (sid,cmd.expected+1,json.dumps(picks)))
    return track(db,sid)


def check_template(db, uid, expected):
    row = db.execute("SELECT revision FROM prompt_template WHERE id=?", (uid,)).fetchone()
    if not row:
        raise HTTPException(404,"本项目中找不到该模板")
    Studio.check(row[0],expected)


def templates(db):
    return [dict(id=uid,revision=rev,name=name,text=text,kind=kind) for uid,rev,name,text,kind in
            db.execute("SELECT id,revision,name,text,kind FROM prompt_template ORDER BY rowid DESC")]


def routes(resolve):
    api = APIRouter()

    @api.get("/scenes/{scene}/prompts")
    def listing(scene: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            layout, body = Studio.current(db,scene)
            tracks = {s["id"]:track(db,s["id"]) for s in body["shots"]}
            return dict(layout=layout,tracks=tracks,templates=templates(db))

    @api.get("/prompt-templates")
    def list_templates(lib=Depends(resolve)):
        with lib.store.transaction() as db:
            return templates(db)

    @api.post("/shots/{sid}/prompts")
    def write(sid: str, body: Draft | Selection | Archive, lib=Depends(resolve)):
        return edit(lib.store,sid,body)

    @api.post("/scenes/{scene}/prompts")
    def batch(scene: str, body: Paste | Choose, lib=Depends(resolve)):
        with lib.store.transaction(True) as db:
            revision, layout = Studio.current(db,scene)
            Studio.check(revision,body.layout)
            ids = [r.sid for r in body.rows]
            selected = set(ids)
            if ids != [s["id"] for s in layout["shots"] if s["id"] in selected]:
                raise HTTPException(422,"请选择本场景内的镜头，按编排顺序提交且不可重复")
            origin = None
            if isinstance(body,Paste):
                if not body.raw.strip():
                    raise HTTPException(422,"请粘贴原稿")
                origin = uuid4().hex
                db.execute("INSERT INTO prompt_import VALUES (?,?)",(origin,body.raw))
            result = {}
            for row in body.rows:
                if isinstance(row,Imported):
                    cmd = Draft(kind="save",expected=row.expected,text=row.text,source="粘贴回稿")
                else:
                    cmd = Selection(kind="pick",expected=row.expected,version=row.version,model="")
                result[row.sid] = apply_edit(db,row.sid,cmd,origin)
            return result

    @api.get("/prompt-imports/{uid}")
    def original(uid: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            row = db.execute("SELECT raw FROM prompt_import WHERE id=?",(uid,)).fetchone()
            if not row:
                raise HTTPException(404,"找不到这次导入的原稿")
            return {"raw":row[0]}

    @api.post("/prompt-templates")
    def save_template(body: Template, lib=Depends(resolve)):
        name = body.name.strip()
        if not name:
            raise HTTPException(422,"请填写模板名称")
        with lib.store.transaction(True) as db:
            if body.id:
                check_template(db,body.id,body.expected)
            else:
                Studio.check(0,body.expected)
            uid = body.id or uuid4().hex
            db.execute("""INSERT INTO prompt_template(id,revision,name,text,kind) VALUES (?,?,?,?,?) ON CONFLICT(id)
                       DO UPDATE SET revision=excluded.revision,name=excluded.name,text=excluded.text,kind=excluded.kind""",
                       (uid,body.expected+1,name,body.text,body.kind))
            return dict(id=uid,revision=body.expected+1,name=name,text=body.text,kind=body.kind)

    @api.delete("/prompt-templates/{uid}")
    def delete_template(uid: str, expected: int, lib=Depends(resolve)):
        with lib.store.transaction(True) as db:
            check_template(db,uid,expected)
            db.execute("DELETE FROM prompt_template WHERE id=?", (uid,))
        return {"id":uid}

    return api
