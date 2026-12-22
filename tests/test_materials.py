import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.library import Transfer, digest
from tests.test_assets import submit
from tests.test_library import picture, version


@pytest.fixture
def project(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as c:
        c.headers["X-Studio"] = "1"
        pid = c.post("/api/projects",json={"name":"素材测试"}).json()["id"]
        lib = app.state.projects.resolve(pid)
        bid = lib.upload([picture(),picture("2.png","green")])["id"]
        for page in (1,2):
            lib.save(bid,page,version())
        result = lib.transfer(bid,1,Transfer(scene="",revision=1,expectedLayout=0,newScene=True,ids=["a","b"]))
        root = "/api/p/"+pid
        yield c,root,lib,bid,result["scene"],result["ids"]


def edit(rev=0,defaults=0,layout=1,**fields):
    return dict(layout=layout,expected=rev,defaults=defaults,settings=fields)


def test_defaults_protection_and_scope(project):
    c,root,lib,bid,scene,(a,b) = project
    url = root+"/scenes/"+scene+"/materials"
    assets = root+"/assets"
    role,look = [submit(c,assets,kind).json()["id"] for kind in ("角色","造型")]
    voice = submit(c,assets,"音色",files=[("voice.wav",b"RIFF"+bytes(4)+b"WAVE"+bytes(80))]).json()["id"]
    sample = c.get(assets).json()[0]["files"][0]["key"]
    bg = submit(c,assets,"背景",files=[("图.png",picture().file.read())]).json()["id"]
    key = c.get(assets).json()[0]["files"][0]["key"]
    ref = dict(asset=bg,file=key,use="背景")
    person = dict(role=role,look=look,voice=voice,voiceFile=sample)
    assert c.put(url+"/default",json=edit(people=[dict(person,voiceFile=key)])).status_code == 422
    assert c.put(url+"/default",json=edit(people=[person],refs=[ref])).is_success
    assert c.post(root+"/lines",json=dict(expected=0,line=dict(text="等等",role=role,offscreen=True,shots=[a]))).is_success
    body = edit(defaults=1,hidden=[bg+"/"+key],people=[dict(role=role,visible=False,look="-")])
    assert c.put(url+"/"+a,json=edit()).status_code == 409
    assert c.put(url+"/"+a,json=body).is_success
    assert c.put(url+"/"+a,json=body).status_code == 409
    assert c.put(url+"/"+b,json=edit(defaults=1,people=[dict(role=role,visible=True)])).is_success
    state = c.get(url).json()
    assert state["lines"][a][0]["offscreen"] and b not in state["lines"]
    assert state["scopes"][b]["settings"]["hidden"] == []
    assert state["scopes"][""]["settings"]["people"][0]["look"] == look
    assert lib.store.read(scene)["layoutRevision"] == 1
    assert c.delete(assets+"/"+voice+"?expected=1").status_code == 409
    assert submit(c,assets,"音色",id=voice,expected=1).status_code == 409
    assert submit(c,assets,"背景",id=bg,expected=1).status_code == 409
    assert c.put(url+"/default",json=edit(1,1)).is_success
    assert c.delete(assets+"/"+voice+"?expected=1").is_success
    assert submit(c,assets,"背景",id=bg,expected=1).is_success


def test_original_recycle_and_multiple_sources(project):
    c,root,lib,bid,scene,(a,b) = project
    base = root+"/scenes/"+scene
    url = base+"/materials"
    uid = c.post(base+"/original?expected=1&after="+a).json()["id"]
    assert [s["id"] for s in lib.store.read(scene)["shots"]] == [a,uid,b]
    assert not c.get(root+"/lines").json()["sample"]
    assert c.post(base+"/original?expected=1").status_code == 409
    assert c.post(root+"/lines",json=dict(expected=0,line=dict(text="脚步",kind="音效",shots=[uid]))).is_success
    assert c.put(url+"/"+uid,json=edit(layout=2,note="雨后")).is_success
    primary = digest(lib.media(a))
    for _ in range(2):
        lib.transfer(bid,2,Transfer(scene=scene,revision=1,expectedLayout=2,supplement=a,ids=["a","b"]))
    assert digest(lib.media(a)) == primary
    assert len(lib.store.read(scene)["shots"]) == 3
    doc = c.get(url).json()["scopes"][a]
    one,two = doc["settings"]["panels"]
    path = url+"/"+a+"/"+one["crop"]
    image = c.get(path)
    assert image.is_success
    assert c.get(url+"/"+b+"/"+one["crop"]).status_code == 404
    one["note"] = "只参考布料"
    one["use"] = "动作参考"
    assert c.put(url+"/"+a,json=edit(doc["revision"],layout=2,panels=[one])).is_success
    assert c.get(url+"/"+a+"/"+two["crop"]).status_code == 404
    lib.save(bid,2,version(1))
    lib.transfer(bid,2,Transfer(scene=scene,revision=2,expectedLayout=2,replace=a,ids=["b"]))
    assert c.get(path).content == image.content
    assert digest(lib.media(a)) != primary
    for n,restore in enumerate([False,True],3):
        assert c.post(base+"/recycle",json=dict(expectedRevision=n,sid=uid,restore=restore)).is_success
        assert (uid in c.get(url).json()["scopes"]) == restore
    state = c.get(url).json()
    assert state["scopes"][uid]["settings"]["note"] == "雨后"
    assert state["lines"][uid][0]["text"] == "脚步"


def test_reject_wrong_project_or_attachment(project):
    c,root,lib,bid,scene,(a,b) = project
    other = c.post("/api/projects",json={"name":"其他项目"}).json()["id"]
    role = submit(c,f"/api/p/{other}/assets").json()["id"]
    url = root+"/scenes/"+scene+"/materials"
    assert c.get(f"/api/p/{other}/scenes/{scene}/materials").status_code == 404
    assert c.put(url+"/"+a,json=edit(people=[dict(role=role)])).status_code == 422
    assert c.put(url+"/wrong",json=edit()).status_code == 422
    assert c.put(url+"/"+a,json=edit(refs=[dict(asset=role,use="道具")])).status_code == 422
    assert not c.get(url).json()["scopes"]
