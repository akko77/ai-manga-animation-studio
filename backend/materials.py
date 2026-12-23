"""Scene defaults and shot references stay independent of layout history."""
import json
import re
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import Field

from .store import StrictModel, Studio


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS material(
        scene TEXT REFERENCES scene(id), sid TEXT NOT NULL, revision INTEGER NOT NULL,
        body TEXT NOT NULL, PRIMARY KEY(scene,sid))""")


class Person(StrictModel):
    role: str
    visible: bool = False
    look: str = ""
    voice: str = ""
    voiceFile: str = ""


class Usage(StrictModel):
    use: Literal["关键帧","背景","画风","道具","动作参考","其他"]
    note: str = Field("", max_length=500)


class Reference(Usage):
    asset: str
    file: str = ""


class Panel(Usage):
    crop: str
    source: str


class Settings(StrictModel):
    people: list[Person] = Field(default_factory=list)
    refs: list[Reference] = Field(default_factory=list)
    hidden: list[str] = Field(default_factory=list)
    panels: list[Panel] = Field(default_factory=list)
    note: str = Field("", max_length=3000)


class Edit(StrictModel):
    layout: int
    expected: int
    defaults: int
    settings: Settings


def read(db, scene, sid):
    row = db.execute("SELECT revision,body FROM material WHERE scene=? AND sid=?", (scene,sid)).fetchone()
    return (row[0],json.loads(row[1])) if row else (0,Settings().model_dump())


def write(db, scene, sid, rev, data):
    db.execute("""INSERT INTO material VALUES (?,?,?,?) ON CONFLICT(scene,sid)
               DO UPDATE SET revision=excluded.revision,body=excluded.body""",
               (scene,sid,rev+1,json.dumps(data)))


def add_panels(db, scene, sid, cards):
    rev, data = read(db,scene,sid)
    seen = {p["crop"] for p in data["panels"]}
    for card in cards:
        if card["crop"] not in seen:
            data["panels"].append(dict(card,use="关键帧",note=""))
            seen.add(card["crop"])
    write(db,scene,sid,rev,data)


def protect(db, uid, retained=None):
    for body, in db.execute("SELECT body FROM material WHERE instr(body,?)>0", (uid,)):
        data = json.loads(body)
        cast = any(uid in (p["role"],p["look"],p["voice"]) if retained is None else
                   p["voice"] == uid and p.get("voiceFile") and p["voiceFile"] not in retained
                   for p in data["people"])
        linked = any(r["asset"] == uid and (retained is None or r["file"] and r["file"] not in retained)
                     for r in data["refs"])
        if cast or linked:
            raise HTTPException(409, "场景或镜头仍引用这份资料或附件，请先解除关联（含回收站）")


def require(condition, message):
    if not condition:
        raise HTTPException(422, message)


def save(store, scene, sid, edit):
    s = edit.settings
    with store.transaction(True) as db:
        layout, body = Studio.current(db,scene)
        Studio.check(layout,edit.layout)
        require(not sid or any(row["id"] == sid for row in body["shots"]), "本场景没有该镜头")
        rev, old = read(db,scene,sid)
        Studio.check(rev,edit.expected)
        version, defaults = read(db,scene,"")
        Studio.check(version,edit.defaults)
        catalog = {uid:(kind,files) for uid,kind,files in db.execute("SELECT id,kind,files FROM catalog_item")}
        require(len({p.role for p in s.people}) == len(s.people), "角色重复")
        for p in s.people:
            require(sid or not p.visible, "请在具体镜头指定画面人物")
            for uid,kind in [(p.role,"角色"), (p.look,"造型"), (p.voice,"音色")]:
                if kind != "角色" and (not uid or uid == "-" and sid):
                    continue
                require(uid in catalog and catalog[uid][0] == kind, f"请检查所选{kind}")
            if p.voiceFile:
                require(p.voice in catalog and any(f["key"] == p.voiceFile for f in json.loads(catalog[p.voice][1])),
                        "请核对角色的音色参考文件")
        require(len({(r.asset,r.file) for r in s.refs}) == len(s.refs), "同一个附件只需添加一次")
        for ref in s.refs:
            require(ref.asset in catalog, "找不到所选资料")
            keys = {f["key"] for f in json.loads(catalog[ref.asset][1])}
            require(not ref.file or ref.file in keys, "资料附件已变化，请重新选择")
            require(catalog[ref.asset][0] != "音色", "请在人物列表设置音色")
        allowed = {r["asset"]+"/"+r["file"] for r in defaults["refs"]} if sid else set()
        require(set(s.hidden) <= allowed, "请检查停用的场景参考")
        panels = {p["crop"]:p for p in old["panels"]}
        require(len({p.crop for p in s.panels}) == len(s.panels), "分格重复")
        doc = s.model_dump()
        doc["panels"] = []
        for p in s.panels:
            require(p.crop in panels, "请从漫画分格添加补充来源")
            doc["panels"].append(dict(panels[p.crop],use=p.use,note=p.note))
        write(db,scene,sid,rev,doc)
        return {"revision":rev+1}


def original(store, scene, expected, after):
    with store.transaction(True) as db:
        rev, layout = Studio.current(db,scene)
        Studio.check(rev,expected)
        shots = layout["shots"]
        ids = [s["id"] for s in shots]
        require(not after or after in ids, "找不到插入位置")
        index = ids.index(after)+1 if after else len(ids)
        group = None
        if 0 < index < len(ids) and shots[index-1]["groupId"] == shots[index]["groupId"]:
            group = shots[index]["groupId"]
            require(not any(g["id"] == group and g["locked"] for g in layout["groups"]),
                    "不能在锁定组内补镜，请先解锁或选中组尾")
        uid = "M"+uuid4().hex[:10]
        shots.insert(index,dict(id=uid,groupId=group))
        card = dict(id=uid,source="原创补镜",region="原创补镜",page=0)
        db.execute("INSERT INTO shot VALUES (?,?,?,?,0)", (uid,scene,json.dumps(card),
                   json.dumps(dict(mode="contain",x=50,y=50))))
        db.execute("UPDATE scene SET revision=revision+1,body=? WHERE id=?", (json.dumps(layout),scene))
        return {"id":uid}


def linked_lines(db, active):
    lines = {}
    for raw, in db.execute("SELECT body FROM dialogue WHERE archived=0 ORDER BY position"):
        line = json.loads(raw)
        for sid in active.intersection(line["shots"]):
            lines.setdefault(sid,[]).append(line)
    return lines


def routes(resolve):
    api = APIRouter(prefix="/scenes/{scene}")

    @api.post("/original")
    def create(scene: str, expected: int, after: str = "", lib=Depends(resolve)):
        return original(lib.store,scene,expected,after)

    @api.get("/materials")
    def listing(scene: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            layout, body = Studio.current(db,scene)
            active = {s["id"] for s in body["shots"]}
            scopes = {sid:dict(revision=rev,settings=json.loads(doc)) for sid,rev,doc in
                      db.execute("SELECT sid,revision,body FROM material WHERE scene=?", (scene,))
                      if not sid or sid in active}
            for scope in scopes.values():
                settings = scope["settings"]
                settings["panels"] = [{k:p[k] for k in Panel.model_fields} for p in settings["panels"]]
            return dict(layout=layout,scopes=scopes,lines=linked_lines(db,active))

    @api.put("/materials/{target}")
    def update(scene: str, target: str, body: Edit, lib=Depends(resolve)):
        return save(lib.store,scene,"" if target == "default" else target,body)

    @api.get("/materials/{sid}/{crop}")
    def image(scene: str, sid: str, crop: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            _, data = read(db,scene,sid)
        path = lib.crops/(crop+".png")
        if (re.fullmatch("[a-f0-9]{64}",crop) and any(p["crop"] == crop for p in data["panels"])
                and path.is_file() and path.resolve().parent == lib.crops.resolve()):
            return FileResponse(path, media_type="image/png")
        raise HTTPException(404,"找不到补充分格")

    return api
