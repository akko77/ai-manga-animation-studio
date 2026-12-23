"""Resolve saved batch inputs and freeze the reviewed text without copying media."""
import hashlib
import json
import re
from tempfile import TemporaryFile
from uuid import uuid4
from zipfile import ZipFile

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import ConfigDict, Field
from starlette.background import BackgroundTask

from . import assets, generation, materials
from .store import StrictModel, Studio


def setup(db):
    db.execute("""CREATE TABLE IF NOT EXISTS export_snapshot(
        id TEXT PRIMARY KEY, scene TEXT REFERENCES scene(id), batch TEXT NOT NULL,
        name TEXT, created TEXT DEFAULT CURRENT_TIMESTAMP, body TEXT NOT NULL)""")


class FileChoice(StrictModel):
    key: str
    label: str = Field(min_length=1, max_length=500)
    enabled: bool
    description: str


class Review(StrictModel):
    model_config = ConfigDict(str_strip_whitespace=False)
    batch: str
    stamp: str
    files: list[FileChoice]
    common: str
    ending: str
    manual: bool
    text: str = Field(min_length=1)


def chosen(db, sid, plan, model):
    uid = plan.picks.get(plan.profile,{}).get(sid)
    if not uid:
        row = db.execute("SELECT picks FROM prompt_track WHERE sid=?", (sid,)).fetchone()
        picks = json.loads(row[0]) if row else {}
        key = model if model in picks else next((k for k in picks if k.lower()==model.lower()),"")
        uid = picks.get(key)
    row = db.execute("SELECT number,text FROM prompt_version WHERE sid=? AND id=? AND archived=0",
                     (sid,uid)).fetchone()
    if not row:
        raise HTTPException(409,"有镜头尚未选稿或指定稿已归档，请重新核对批次")
    return dict(id=uid,number=row[0],text=row[1])


class Attachments:
    def __init__(self, db, lib):
        self.lib = lib
        self.items = {}
        self.fingerprints = {}
        self.alerts = []
        self.catalog = {uid:(name,json.loads(files)) for uid,name,files in
                        db.execute("SELECT id,name,files FROM catalog_item")}

    def add(self, path, name, url, sid, purpose, label="", audio=False, enabled=True):
        from .library import digest
        if path not in self.fingerprints:
            valid = path.resolve().is_relative_to(self.lib.base.resolve()) and path.is_file()
            self.fingerprints[path] = digest(path) if valid else ""
        fingerprint = self.fingerprints[path]
        key = fingerprint or "missing:"+url
        item = self.items.setdefault(key,dict(key=key,name=name,url=url,audio=audio,missing=not fingerprint,
                                              storage=path.relative_to(self.lib.base).as_posix() if fingerprint else "",
                                              enabled=False,label=name,uses=[]))
        if label:
            item["label"] = label
        item["enabled"] |= enabled
        use = dict(sid=sid,purpose=purpose)
        if use not in item["uses"]:
            item["uses"].append(use)
        return key

    def panel(self, card, sid, url, label="", purpose=""):
        crop = card.get("crop")
        if crop:
            materials.require(re.fullmatch("[0-9a-f]{64}",crop),"分镜来源异常")
            name = crop+".png"
            path = self.lib.crops/name
        else:
            name = card["source"]
            folder = self.lib.base/"images"
            path = next((folder/(sid+ext) for ext in (".jpg",".jpeg",".png",".webp")
                         if (folder/(sid+ext)).is_file()),folder/sid)
        return self.add(path,name,url,sid,purpose,label)

    def asset(self, sid, uid, key, purpose, audio=False):
        name,files = self.catalog.get(uid,("",[]))
        choices = [f for f in files if not key or key==f["key"]]
        if not choices:
            self.alerts.append(dict(sid=sid,text=(name or purpose)+" 未绑定附件"))
        optional = audio and len(choices)>1
        if optional:
            self.alerts.append(dict(sid=sid,text=name+" 有多个音频候选，请勾选需要的参考"))
        for f in choices:
            self.add(assets.file_path(self.lib,f["key"]),f["name"],"assets/"+uid+"/"+f["key"],
                     sid,purpose,audio=audio,enabled=not optional)

    def references(self, scene, sid, defaults, local, people, aliases):
        common = {p["role"]:p for p in defaults["people"]}
        specific = {p["role"]:p for p in local["people"]}
        for role,person in people.items():
            alias = aliases[role]
            if role.startswith("speaker:"):
                self.alerts.append(dict(sid=sid,text=alias+" 为手填发声者，未关联音色"))
                continue
            p,base = specific.get(role,{}),common.get(role,{})
            if person["visible"]:
                look = p.get("look") or base.get("look") or role
                if look!="-":
                    self.asset(sid,look,"",alias+"人设图")
            if person["speaks"]:
                source = p if p.get("voice") else base
                voice = source.get("voice")
                if not voice:
                    self.alerts.append(dict(sid=sid,text=alias+" 未指定音色"))
                elif voice!="-":
                    self.asset(sid,voice,source.get("voiceFile"),alias+"音色参考",True)
        refs = [r for r in defaults["refs"] if r["asset"]+"/"+r["file"] not in local["hidden"]]
        for r in refs+local["refs"]+local["panels"]:
            purpose = r["use"]+"参考" if r["use"]!="动作参考" else r["use"]
            if r["note"]:
                purpose += "，"+r["note"]
            if "crop" in r:
                self.panel(r,sid,f"scenes/{scene}/materials/{sid}/"+r["crop"],purpose=purpose)
            else:
                self.asset(sid,r["asset"],r["file"],purpose)


def reference_roles(cast, choices):
    # Keep batch-only references separate from actual appearances and dialogue.
    refs = {sid:{k:dict(p) for k,p in people.items()} for sid,people in cast.items()}
    for role,choice in choices.items():
        for flag,enabled in (("visible",choice.look),("speaks",choice.voice)):
            if enabled is None or enabled and any(p.get(role,{}).get(flag) for p in cast.values()):
                continue
            for people in refs.values():
                if enabled or role in people:
                    people.setdefault(role,dict(visible=False,speaks=False))[flag] = enabled
    return refs


def resolve_inputs(db, lib, scene, uid):
    layout,body = Studio.current(db,scene)
    row = db.execute("SELECT serial,revision,body FROM generation_batch WHERE scene=? AND id=?",
                     (scene,uid)).fetchone()
    if not row:
        raise HTTPException(404,"未找到本场景的生成批次")
    serial,revision,raw = row
    plan = generation.Batch.model_validate_json(raw)
    order = {s["id"]:i+1 for i,s in enumerate(body["shots"])}
    cast = generation.validate(db,scene,set(order),plan)
    refs = reference_roles(cast,plan.media)
    profile = next(p for p in generation.profiles(db) if p["id"]==plan.profile)
    files = Attachments(db,lib)
    defaults = materials.read(db,scene,"")[1]
    shots = []
    for sid in plan.shots:
        card = json.loads(db.execute("SELECT content FROM shot WHERE id=?",(sid,)).fetchone()[0])
        version = chosen(db,sid,plan,profile["body"]["model"])
        frame = ""
        if card["page"]:
            label = plan.labels.get(card.get("crop") or card["source"],"")
            frame = files.panel(card,sid,"media/"+sid,label)
        local = materials.read(db,scene,sid)[1]
        files.references(scene,sid,defaults,local,refs[sid],plan.aliases)
        shots.append(dict(sid=sid,n=order[sid],frame=frame,region=card["region"],version=version))
    result = dict(batch=uid,name=plan.name or f"批次 {serial:02}",revision=revision,layout=layout,
                  profile=profile,seconds=plan.seconds,aliases=plan.aliases,people=cast,shots=shots,
                  files=list(files.items.values()),alerts=files.alerts)
    if plan.media:
        result["sceneRoles"] = {k:v for k,v in generation.scene_roles(db,scene).items() if k in plan.aliases}
    result["stamp"] = hashlib.sha256(json.dumps(result,sort_keys=True).encode()).hexdigest()
    return result


def package(lib, doc):
    files = {f["key"]:f for f in doc["source"]["files"]}
    folders = {lib.base.resolve()/k for k in ("images","assets","crops")}
    stream = TemporaryFile()
    try:
        with ZipFile(stream,"w") as archive:
            archive.writestr("prompt.txt",doc["review"]["text"].encode("utf-8"))
            names,lines = set(),[]
            for choice in doc["review"]["files"]:
                if not choice["enabled"]:
                    continue
                f = files[choice["key"]]
                path = lib.base/f["storage"]
                if f["missing"] or not path.is_file() or path.resolve().parent not in folders:
                    raise HTTPException(409,"文件缺失或内容已改变，请核对 "+f["name"])
                name = re.sub(r'[\\/:*?"<>|\x00-\x1f]',"_",f["name"]).strip(" .") or "file"
                if name.casefold() in names:
                    name = f"{len(lines)+1:02}/"+name
                names.add(name.casefold())
                fingerprint = hashlib.sha256()
                with path.open("rb") as src, archive.open("media/"+name,"w") as dest:
                    while chunk := src.read(1024*1024):
                        fingerprint.update(chunk)
                        dest.write(chunk)
                if fingerprint.hexdigest()!=f["key"]:
                    raise HTTPException(409,"文件内容已改变，请核对 "+f["name"])
                lines.append(f"{len(lines)+1:02}    {name}    {choice['label']}")
            archive.writestr("attachments.txt","\n".join(lines).encode("utf-8"))
        stream.seek(0)
        return StreamingResponse(iter(lambda:stream.read(1024*1024),b""), media_type="application/zip",
                                 headers={"Content-Disposition":'attachment; filename="prompt.zip"'},
                                 background=BackgroundTask(stream.close))
    except Exception:
        stream.close()
        raise


def routes(resolve):
    api = APIRouter(prefix="/scenes/{scene}")

    @api.get("/batches/{uid}/export")
    def prepare(scene: str, uid: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            return resolve_inputs(db,lib,scene,uid)

    @api.post("/exports")
    def freeze(scene: str, review: Review, lib=Depends(resolve)):
        with lib.store.transaction(True) as db:
            source = resolve_inputs(db,lib,scene,review.batch)
            if source["stamp"]!=review.stamp:
                raise HTTPException(409,"批次、稿件或附件已变化，请保留手稿并重新打开组装")
            keys = [f.key for f in review.files]
            materials.require(sorted(keys)==sorted(f["key"] for f in source["files"]),"请核对附件清单")
            materials.require(review.text.strip(),"终稿不能为空")
            uid = uuid4().hex
            doc = dict(source=source,review=review.model_dump())
            db.execute("INSERT INTO export_snapshot(id,scene,batch,name,body) VALUES (?,?,?,?,?)",
                       (uid,scene,review.batch,source["name"],json.dumps(doc,ensure_ascii=False)))
            return {"id":uid}

    @api.get("/exports")
    def history(scene: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            return [dict(id=k,batch=b,name=n,created=t) for k,b,n,t in db.execute(
                "SELECT id,batch,name,created FROM export_snapshot WHERE scene=? ORDER BY rowid DESC",(scene,))]

    @api.get("/exports/{uid}")
    def detail(scene: str, uid: str, lib=Depends(resolve)):
        with lib.store.transaction() as db:
            row = db.execute("SELECT body FROM export_snapshot WHERE scene=? AND id=?",(scene,uid)).fetchone()
            if not row:
                raise HTTPException(404,"未找到本场景的快照")
            return json.loads(row[0])

    @api.get("/exports/{uid}/package")
    def download(scene: str, uid: str, lib=Depends(resolve)):
        return package(lib,detail(scene,uid,lib))

    return api
