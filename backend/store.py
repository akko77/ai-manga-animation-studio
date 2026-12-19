"""Atomic scene edits. Shot content and thumbnail preferences live outside layout history."""
import json
import sqlite3
from contextlib import contextmanager, closing
from pathlib import Path
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Group(StrictModel):
    id: str = Field(min_length=1, max_length=64)
    name: str = Field(min_length=1, max_length=60)
    locked: bool = False
    note: str = Field(default="", max_length=3000)


class Member(StrictModel):
    id: str
    groupId: str | None


class Operation(StrictModel):
    expectedRevision: int = Field(ge=0)
    operationId: str = Field(min_length=1, max_length=80)


class Edit(Operation):
    shots: list[Member]
    groups: list[Group]


class Undo(Operation):
    targetChangeId: str


class Thumbnail(StrictModel):
    expectedRevision: int
    sourceLinkId: str
    mode: Literal["cover", "contain"]
    x: float = Field(ge=0, le=100)
    y: float = Field(ge=0, le=100)


def sample():
    names = "换衣 三人对话 袖套落地 解扣 戴兜帽 斗篷掠过 试探 听见低笑 撑地 改口 揭晓".split()
    cards = []
    for n, title in enumerate(names, 1):
        cards.append(dict(id=f"S{n:02}", title=title, source=f"S{4 if n == 5 else n:02}.jpg",
                          page=34 if n < 7 else 35 if n < 11 else 36,
                          region={4:"上方分格", 5:"下方分格"}.get(n, "全图")))
    return cards


def members(layout, gid):
    return [s["id"] for s in layout["shots"] if s["groupId"] == gid]


def validate(old, new):
    ids = [s["id"] for s in new["shots"]]
    if sorted(ids) != sorted(s["id"] for s in old["shots"]):
        raise HTTPException(422, "镜头重复、缺失或来自其他场景")
    groups = {g["id"]: g for g in new["groups"]}
    order = [s["groupId"] for s in new["shots"]]
    if len(groups) != len(new["groups"]) or set(groups) != set(order) - {None}:
        raise HTTPException(422, "组为空、重复或不存在")
    seen = set()
    last = None
    for gid in order:
        if gid is not None and gid != last:
            if gid in seen:
                raise HTTPException(422, "同一动作组的镜头必须相邻")
            seen.add(gid)
        last = gid
    for group in old["groups"]:
        gid = group["id"]
        if group["locked"] and set(members(old, gid)) != set(members(new, gid)):
            raise HTTPException(422, "请先解锁动作组，再改变成员")


class Studio:
    def __init__(self, path: Path, cards=None):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction(write=True) as db:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 1:
                return
            if version != 0:
                raise RuntimeError("未知数据库版本，请检查备份")
            db.execute("CREATE TABLE scene(id TEXT PRIMARY KEY, revision INTEGER, body TEXT)")
            db.execute("""CREATE TABLE shot(id TEXT PRIMARY KEY, scene TEXT REFERENCES scene(id),
                        content TEXT, focus TEXT, revision INTEGER)""")
            db.execute("""CREATE TABLE history(scene TEXT REFERENCES scene(id), op TEXT,
                        revision INTEGER, request TEXT, previous TEXT, result TEXT,
                        undo INTEGER, PRIMARY KEY(scene, op))""")
            db.execute("""CREATE TABLE snapshot(id INTEGER PRIMARY KEY, scene TEXT REFERENCES scene(id),
                        revision INTEGER, body TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP)""")
            seed = cards if cards is not None else sample()
            groups = [] if cards is not None else [
                Group(id=k, name=n).model_dump() for k, n in
                zip("ABC", ["换衣与对话", "斗篷动作", "试探与揭晓"])]
            rows = [dict(id=c["id"], groupId="AAABBBCCCCC"[i] if groups else None)
                    for i, c in enumerate(seed)]
            db.execute("INSERT INTO scene VALUES ('noise',0,?)",
                       (json.dumps(dict(shots=rows, groups=groups)),))
            for card in seed:
                y = {"上方分格": 0, "下方分格": 100}.get(card.get("region"), 50)
                db.execute("INSERT INTO shot VALUES (?, 'noise', ?, ?, 0)",
                           (card["id"], json.dumps(card), json.dumps(dict(mode="cover", x=50, y=y))))
            db.execute("PRAGMA user_version=1")

    @contextmanager
    def transaction(self, write=False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    @staticmethod
    def current(db, scene):
        row = db.execute("SELECT revision,body FROM scene WHERE id=?", (scene,)).fetchone()
        if not row:
            raise HTTPException(404, "场景不存在")
        return row[0], json.loads(row[1])

    @staticmethod
    def check(actual, expected):
        if actual != expected:
            raise HTTPException(409, {"revision": actual, "message": "其他窗口已修改，请重新加载"})

    def read(self, scene):
        with self.transaction() as db:
            revision, body = self.current(db, scene)
            cards = []
            for sid, content, focus, rev in db.execute(
                    "SELECT id,content,focus,revision FROM shot WHERE scene=?", (scene,)):
                cards.append(dict(**json.loads(content), focus=json.loads(focus),
                                  focusRevision=rev, sourceLinkId=sid))
            last = db.execute("SELECT op FROM history WHERE scene=? AND revision=? AND undo=0",
                              (scene, revision)).fetchone()
            snaps = [dict(id=i, revision=r, shots=json.loads(b)["shots"], created=t)
                     for i, r, b, t in db.execute(
                         "SELECT id,revision,body,created FROM snapshot WHERE scene=? ORDER BY id DESC",
                         (scene,))]
            return dict(**body, layoutRevision=revision, cards=cards, undoId=last and last[0],
                        snapshots=snaps)

    def apply(self, scene, command: Edit | Undo):
        undo = isinstance(command, Undo)
        request = command.model_dump_json()
        with self.transaction(write=True) as db:
            cached = db.execute("SELECT request,result FROM history WHERE scene=? AND op=?",
                                (scene, command.operationId)).fetchone()
            if cached:
                if cached[0] != request:
                    raise HTTPException(409, "操作编号已用于另一项变更")
                return json.loads(cached[1])
            rev, old = self.current(db, scene)
            self.check(rev, command.expectedRevision)
            if undo:
                row = db.execute("""SELECT previous FROM history WHERE scene=? AND op=?
                                    AND revision=? AND undo=0""",
                                 (scene, command.targetChangeId, rev)).fetchone()
                if not row:
                    raise HTTPException(409, "只能撤销最近一次编排")
                new = json.loads(row[0])
            else:
                new = command.model_dump(include={"shots", "groups"})
                validate(old, new)
            result = dict(**new, layoutRevision=rev + 1)
            db.execute("UPDATE scene SET revision=?,body=? WHERE id=?",
                       (rev + 1, json.dumps(new), scene))
            db.execute("INSERT INTO history VALUES (?,?,?,?,?,?,?)", (
                scene, command.operationId, rev + 1, request, json.dumps(old),
                json.dumps(result), int(undo)))
            return result

    def focus(self, sid, data: Thumbnail):
        with self.transaction(write=True) as db:
            row = db.execute("SELECT revision FROM shot WHERE id=?", (sid,)).fetchone()
            if not row or data.sourceLinkId != sid:
                raise HTTPException(404, "镜头来源不存在")
            self.check(row[0], data.expectedRevision)
            body = data.model_dump(include={"mode", "x", "y"})
            db.execute("UPDATE shot SET revision=revision+1,focus=? WHERE id=?", (json.dumps(body), sid))
            return dict(focusRevision=row[0]+1, focus=body)

    def snapshot(self, scene, expected):
        with self.transaction(write=True) as db:
            rev, layout = self.current(db, scene)
            self.check(rev, expected)
            cursor = db.execute("INSERT INTO snapshot(scene,revision,body) VALUES (?,?,?)",
                                (scene, rev, json.dumps(layout)))
            return {"id": cursor.lastrowid}
