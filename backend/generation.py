"""Local generation plans. Never modify the storyboard or the selected prompt tracks."""
import json
from time import time_ns
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from .materials import linked_lines, read, require
from .store import StrictModel, Studio

Label = Annotated[str, Field(min_length=1, max_length=100)]
Limit = Annotated[int, Field(ge=0, le=100000000)]


class Profile(StrictModel):
    platform: Label
    model: Label
    pattern: Label
    images: Limit | None = None
    audio: Limit | None = None
    seconds: Limit | None = None
    chars: Limit | None = None


class RoleMedia(StrictModel):
    look: bool | None = None
    voice: bool | None = None


class Batch(StrictModel):
    name: str = Field("", max_length=100)
    profile: str
    seconds: float | None = Field(None, gt=0, allow_inf_nan=False)
    shots: list[str] = Field(min_length=1)
    aliases: dict[str, Label]
    media: dict[str, RoleMedia] = Field(default_factory=dict)
    picks: dict[str, dict[str, str]]
    labels: dict[str, Annotated[str, Field(min_length=1, max_length=500)]]


class Save(StrictModel):
    id: str = ""
    revision: int = Field(ge=0)


class SaveProfile(Save):
    body: Profile


class SaveBatch(Save):
    layout: int
    body: Batch


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS generation_profile(
        id TEXT PRIMARY KEY, revision INTEGER NOT NULL, body TEXT NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS generation_batch(
        id TEXT PRIMARY KEY, scene TEXT REFERENCES scene(id), serial INTEGER,
        revision INTEGER NOT NULL, body TEXT NOT NULL, updated INTEGER, UNIQUE(scene,serial))""")
    preset = Profile(platform="Updream",model="HappyWan",pattern="[{文件名}]",
                     images=25,audio=5,seconds=45,chars=20000)
    db.execute("INSERT OR IGNORE INTO generation_profile VALUES ('updream',1,?)",
               (preset.model_dump_json(),))


def participants(db, scene, ids):
    people = {sid:{} for sid in ids}
    names = dict(db.execute("SELECT id,name FROM catalog_item WHERE kind='角色'"))
    for sid,raw in db.execute("SELECT sid,body FROM material WHERE scene=?", (scene,)):
        if sid in people:
            for p in json.loads(raw)["people"]:
                if p["visible"]:
                    key = p["role"]
                    people[sid][key] = dict(name=names[key],visible=True,speaks=False,off=False)
    for sid,lines in linked_lines(db,set(ids)).items():
        for line in lines:
            role, speaker = line["role"],line["speaker"]
            if line["kind"] in ("音效","待整理") or not (role or speaker):
                continue
            key = role or "speaker:"+speaker
            who = people[sid].setdefault(key,dict(name=names.get(role,speaker),visible=False,off=False))
            who["speaks"] = True
            who["off"] |= line["offscreen"]
    return people


def scene_roles(db, scene):
    roles = read(db,scene,"")[1]["people"]
    names = dict(db.execute("SELECT id,name FROM catalog_item WHERE kind='角色'"))
    return {p["role"]:names[p["role"]] for p in roles}


def check(row, revision):
    if not row:
        raise HTTPException(404,"记录已删除或不属于当前项目和场景")
    Studio.check(row[0],revision)


def profiles(db):
    return [dict(id=k,revision=r,body=json.loads(b)) for k,r,b in
            db.execute("SELECT id,revision,body FROM generation_profile ORDER BY rowid")]


def validate(db, scene, ids, batch):
    selected = set(batch.shots)
    require(len(selected)==len(batch.shots) and selected.issubset(ids),"镜头重复、已回收或不在本场景中")
    rules = {p["id"] for p in profiles(db)}
    require(batch.profile in rules and batch.picks.keys() <= rules,"请检查平台规则")
    if batch.labels:
        cards = [json.loads(raw) for sid,raw in db.execute(
            "SELECT id,content FROM shot WHERE scene=?",(scene,)) if sid in selected]
        frames = {c.get("crop") or c["source"] for c in cards if c["page"]}
        require(batch.labels.keys() <= frames,"主图标签不属于本批镜头")
    people = participants(db,scene,selected)
    require(not batch.media or batch.media.keys() <= scene_roles(db,scene).keys(),
            "场景角色已变化，请重新核对本批素材")
    extra = {k for k,m in batch.media.items() if m.look or m.voice}
    require(batch.aliases.keys()==extra | {k for cast in people.values() for k in cast},
            "参与者有变化，请重新核对代称")
    require(len(set(batch.aliases.values()))==len(batch.aliases),"本批角色代称不能重复")
    for picks in batch.picks.values():
        for sid,uid in picks.items():
            require(sid in selected and db.execute(
                "SELECT 1 FROM prompt_version WHERE sid=? AND id=? AND archived=0",(sid,uid)).fetchone(),
                "指定稿已归档或不属于对应镜头，请重新选稿")
    return people


def routes(resolve):
    api = APIRouter()

    @api.get("/scenes/{scene}/batches")
    def listing(scene: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            rev,layout = Studio.current(db,scene)
            ids = [s["id"] for s in layout["shots"]]
            batches = [dict(id=k,serial=n,revision=r,body=json.loads(b)) for k,n,r,b in db.execute(
                "SELECT id,serial,revision,body FROM generation_batch WHERE scene=? ORDER BY updated DESC",(scene,))]
            return dict(layout=rev,batches=batches,profiles=profiles(db),people=participants(db,scene,ids),
                        sceneRoles=scene_roles(db,scene))

    @api.post("/generation-profiles")
    def save_rule(edit: SaveProfile, lib=Depends(resolve)):
        p = edit.body
        require("{文件名}" in p.pattern or "{序号}" in p.pattern,"引用方式需包含 {文件名} 或 {序号}")
        with lib.store.transaction(True) as db:
            if edit.id:
                check(db.execute("SELECT revision FROM generation_profile WHERE id=?",(edit.id,)).fetchone(),edit.revision)
            else:
                Studio.check(0,edit.revision)
            for rule in profiles(db):
                other = rule["body"]
                if rule["id"]!=edit.id:
                    require((p.platform.casefold(),p.model.casefold()) !=
                            (other["platform"].casefold(),other["model"].casefold()),"该平台和模型已有规则")
            key = edit.id or uuid4().hex
            db.execute("""INSERT INTO generation_profile VALUES (?,?,?) ON CONFLICT(id)
                       DO UPDATE SET revision=excluded.revision,body=excluded.body""",
                       (key,edit.revision+1,p.model_dump_json()))
            return dict(id=key,revision=edit.revision+1,body=p)

    @api.delete("/generation-profiles/{uid}")
    def delete_rule(uid: str, revision: int, lib=Depends(resolve)):
        with lib.store.transaction(True) as db:
            require(uid!="updream","请保留初始规则")
            check(db.execute("SELECT revision FROM generation_profile WHERE id=?",(uid,)).fetchone(),revision)
            for raw, in db.execute("SELECT body FROM generation_batch"):
                batch = json.loads(raw)
                if uid==batch["profile"] or uid in batch["picks"]:
                    raise HTTPException(409,"仍有批次使用该规则或选稿，请先解除关联")
            db.execute("DELETE FROM generation_profile WHERE id=?",(uid,))
            return {"id":uid}

    @api.post("/scenes/{scene}/batches")
    def save_batch(scene: str, edit: SaveBatch, lib=Depends(resolve)):
        with lib.store.transaction(True) as db:
            rev,layout = Studio.current(db,scene)
            Studio.check(rev,edit.layout)
            validate(db,scene,{s["id"] for s in layout["shots"]},edit.body)
            key = edit.id or uuid4().hex
            if edit.id:
                row = db.execute("SELECT revision,serial FROM generation_batch WHERE scene=? AND id=?",
                                 (scene,key)).fetchone()
                check(row,edit.revision)
                serial = row[1]
            else:
                Studio.check(0,edit.revision)
                serial = db.execute("SELECT COALESCE(MAX(serial),0)+1 FROM generation_batch WHERE scene=?",
                                    (scene,)).fetchone()[0]
            db.execute("""INSERT INTO generation_batch VALUES (?,?,?,?,?,?) ON CONFLICT(id)
                       DO UPDATE SET revision=excluded.revision,body=excluded.body,updated=excluded.updated""",
                       (key,scene,serial,edit.revision+1,edit.body.model_dump_json(),time_ns()))
            return dict(id=key,serial=serial,revision=edit.revision+1,body=edit.body)

    @api.delete("/scenes/{scene}/batches/{uid}")
    def delete_batch(scene: str, uid: str, revision: int, lib=Depends(resolve)):
        with lib.store.transaction(True) as db:
            Studio.current(db,scene)
            check(db.execute("SELECT revision FROM generation_batch WHERE scene=? AND id=?",
                             (scene,uid)).fetchone(),revision)
            db.execute("DELETE FROM generation_batch WHERE scene=? AND id=?",(scene,uid))
            return {"id":uid}

    return api
