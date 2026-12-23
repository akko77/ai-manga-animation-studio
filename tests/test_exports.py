from io import BytesIO
from zipfile import ZipFile

from backend.library import Transfer, digest
from tests.test_assets import submit
from tests.test_generation import plan
from tests.test_library import picture
from tests.test_materials import project, edit
from tests.test_prompts import draft, pick


def prepare(c,root,scene,shots,**kwargs):
    base=root+"/scenes/"+scene
    for i,sid in enumerate(shots):
        url=root+"/shots/"+sid+"/prompts"
        for j in range(2):
            uid=c.post(url,json=draft(j*2,f"原稿{i}-{j}")).json()["versions"][0]["id"]
            assert c.post(url,json=pick(j*2+1,uid,"happywan" if j else "")).is_success
    batch=c.post(base+"/batches",json=plan(shots,**kwargs)).json()
    return base+"/batches/"+batch["id"]+"/export",base+"/exports"


def review(source):
    return dict(batch=source["batch"],stamp=source["stamp"],manual=True,common="  通用段\n",
                ending="结尾",text="  手工终稿\n\n",files=[
                    dict(key=f["key"],enabled=True,label=f["name"],description="") for f in source["files"]])


def test_resolve_attachments(project):
    c,root,lib,bid,scene,(a,b)=project
    assets=root+"/assets"
    base=root+"/scenes/"+scene
    role=submit(c,assets,files=[("role.png",picture().file.read())]).json()["id"]
    look=submit(c,assets,"造型",files=[("图.png",picture(color="red").file.read())]).json()["id"]
    bg=submit(c,assets,"背景",files=[("图.png",picture(color="black").file.read())]).json()["id"]
    voice=submit(c,assets,"音色",files=[("音.wav",b"RIFF"+bytes(4)+b"WAVE"+bytes(80))]).json()["id"]
    defaults=edit(people=[dict(role=role,look=look,voice=voice)],refs=[dict(asset=bg,use="背景",note="只参考光线")])
    assert c.put(base+"/materials/default",json=defaults).is_success
    assert c.put(base+"/materials/"+a,json=edit(defaults=1,hidden=[bg+"/"],note="私人备注")).is_success
    assert c.put(base+"/materials/"+b,json=edit(defaults=1,people=[dict(role=role,visible=True)])).is_success
    assert c.post(root+"/lines",json=dict(expected=0,line=dict(text="仅作上下文",role=role,shots=[a],offscreen=True))).is_success
    lib.transfer(bid,2,Transfer(scene=scene,revision=1,expectedLayout=1,supplement=a,ids=["a"]))
    url,history=prepare(c,root,scene,[b,a],aliases={role:"角色7"})
    response=c.get(url)
    doc=response.json()
    assert "私人备注" not in response.text and "仅作上下文" not in response.text
    assert [s["version"]["text"] for s in doc["shots"]]==["原稿0-1","原稿1-1"]
    assert len(doc["files"])==5  # two identical primary crops, one supplement and three references
    files={f["key"]:f for f in doc["files"]}
    assert len(files[digest(lib.media(a))]["uses"])==2
    assert all(c.get(root+"/"+f["url"]).is_success for f in files.values())
    assert sum(f["name"]=="图.png" for f in files.values())==2
    assert [f["uses"] for f in files.values() if f["audio"]]==[[dict(sid=a,purpose="角色7音色参考")]]
    assert [f["uses"][0] for f in files.values() if f["name"]=="图.png"]==[
        dict(sid=b,purpose="角色7人设图"),dict(sid=b,purpose="背景参考，只参考光线")]
    command=review(doc)
    command["files"][0]["enabled"]=False
    uid=c.post(history,json=command).json()["id"]
    with ZipFile(BytesIO(c.get(history+"/"+uid+"/package").content)) as archive:
        assert archive.read("prompt.txt").decode()==command["text"]
        assert len(archive.namelist())==6
        assert len([name for name in archive.namelist() if name.endswith("/图.png")])==2
        assert archive.read("media/音.wav").startswith(b"RIFF")


def test_scene_only_references_and_shot_override(project):
    c,root,lib,bid,scene,(a,b)=project
    base=root+"/scenes/"+scene
    role=submit(c,root+"/assets",files=[("role.png",picture(color="navy").file.read())]).json()["id"]
    voice=submit(c,root+"/assets","音色",files=[("ref.wav",b"RIFF"+bytes(4)+b"WAVE"+bytes(80))]).json()["id"]
    choices=dict(aliases={role:"旅人"},media={role:dict(look=True,voice=True)})
    assert c.post(base+"/batches",json=plan([a],**choices)).status_code==422
    assert c.put(base+"/materials/default",json=edit(people=[dict(role=role,voice=voice)])).is_success
    assert c.get(base+"/batches").json()["sceneRoles"]=={role:"白"}
    url,history=prepare(c,root,scene,[a,b],**choices)
    doc=c.get(url).json()
    assert doc["people"]=={a:{},b:{}}
    assert {f["name"] for f in doc["files"] if f["url"].startswith("assets/")}=={"role.png","ref.wav"}
    assert c.put(base+"/materials/"+a,json=edit(defaults=1,people=[dict(role=role,look="-")])).is_success
    assert c.post(history,json=review(doc)).status_code==409
    files={f["name"]:f["uses"] for f in c.get(url).json()["files"]}
    assert files["role.png"]==[dict(sid=b,purpose="旅人人设图")]
    assert len(files["ref.wav"])==2
    assert c.post(root+"/lines",json=dict(expected=0,line=dict(text="台词",role=role,shots=[b],offscreen=True))).is_success
    assert len(next(f for f in c.get(url).json()["files"] if f["audio"])["uses"])==1
    choices["media"][role]["voice"]=False
    batch=c.post(base+"/batches",json=plan([b],**choices)).json()
    result=c.get(base+"/batches/"+batch["id"]+"/export").json()
    assert result["people"][b][role]["off"] and not any(f["audio"] for f in result["files"])
    assert c.put(base+"/materials/default",json=edit(rev=1,defaults=1)).is_success
    assert c.get(url).status_code==422


def test_freeze_and_isolation(project):
    c,root,lib,bid,scene,ids=project
    url,history=prepare(c,root,scene,ids)
    source=c.get(url).json()
    command=review(source)
    assert c.post(history,json=dict(command,files=[])).status_code==422
    uid=c.post(history,json=command).json()["id"]
    assert c.get(history).json()[0]["id"]==uid
    assert c.get(root+"/scenes/other/exports/"+uid).status_code==404
    assert c.post(root+"/shots/"+ids[0]+"/prompts",json=pick(4,"","happywan")).is_success
    assert c.post(history,json=command).status_code==409
    assert c.delete(url.removesuffix("/export")+"?revision=1").is_success
    assert c.get(history+"/"+uid).json()==dict(source=source,review=command)
    assert c.get(history+"/"+uid+"/package").is_success
    lib.media(ids[0]).write_bytes(b"changed")
    assert c.get(history+"/"+uid+"/package").status_code==409


def test_missing_and_unbound(project):
    c,root,lib,bid,scene,(a,b)=project
    assert c.post(root+"/lines",json=dict(expected=0,line=dict(text="x",speaker="客人",shots=[a]))).is_success
    url,history=prepare(c,root,scene,[a],aliases={"speaker:客人":"访客"})
    source=c.get(url).json()
    assert "手填" in source["alerts"][0]["text"]
    lib.media(a).rename(lib.base/"unlinked.png")
    assert c.get(url).json()["files"][0]["missing"]
    assert c.post(history,json=review(source)).status_code==409
