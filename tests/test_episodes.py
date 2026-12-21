import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.library import Transfer
from tests.test_library import picture, version


@pytest.fixture
def studio(tmp_path):
    app=create_app(tmp_path)
    with TestClient(app) as client:
        client.headers["X-Studio"]="1"
        pid=client.post("/api/projects",json={"name":"短篇"}).json()["id"]
        lib=app.state.projects.resolve(pid)
        bid=lib.upload([picture("1.png"),picture("2.png","red")])["id"]
        lib.save(bid,1,version())
        yield client, "/api/p/"+pid+"/", lib, bid


def plan(pages=None,scenes=None,expected=0):
    return dict(pages=pages or [],scenes=scenes or [],expected=expected)


def make_scene(lib,bid):
    return lib.transfer(bid,1,Transfer(scene="",revision=1,expectedLayout=0,newScene=True,ids=["a"]))["scene"]


def test_cross_book_order_and_revisions(studio):
    c,root,lib,bid=studio
    endpoint=root+"episodes"
    second=lib.upload([picture("B.png","yellow")])["id"]
    a,b=dict(book=bid,page=2),dict(book=second,page=1)
    data=c.post(endpoint,json=plan([b,a,b])).json()
    assert data["number"]==1 and data["pages"]==[b,a]
    url=endpoint+"/"+data["id"]
    for bad in [dict(book=bid,page=3),dict(book="alien",page=1),dict(book=bid,page=0)]:
        assert c.put(url,json=plan([a,bad],expected=1)).status_code==422
    assert c.put(url,json=plan(scenes=["other"],expected=1)).status_code==404
    update=dict(**plan([a,b],expected=1),name="夜路")
    assert c.put(url,json=update).is_success
    assert c.put(url,json=update).status_code==409
    assert c.delete(url+"?expected=1").status_code==409
    new=c.get(root+"library").json()["episodes"][0]
    assert new["name"]=="夜路" and new["pages"]==[a,b]
    assert c.delete(url+"?expected=2").is_success
    assert c.post(endpoint,json=plan()).json()["number"]==2


def test_new_scene_assignment_is_atomic(studio):
    c,root,lib,bid=studio
    e=c.post(root+"episodes",json=plan()).json()
    url=root+"books/"+bid+"/1/shots"
    request=dict(scene="",newScene=True,revision=1,expectedLayout=0,ids=["b"],
                 episode=dict(id=e["id"],expected=1))
    r=c.post(url,json=request).json()
    assert c.post(url,json=request).status_code==409
    assert c.post(url,json={**request,"scene":r["scene"],"newScene":False}).status_code==422
    foreign=c.post("/api/projects",json={"name":"其他项目"}).json()["id"]
    wrong=c.post("/api/p/"+foreign+"/episodes",json=plan()).json()
    request["episode"]["id"]=wrong["id"]
    assert c.post(url,json=request).status_code==404
    result=c.get(root+"library").json()
    assert result["episodes"][0]["scenes"]==[r["scene"]]
    assert result["episodes"][0]["revision"]==2
    assert len(result["scenes"])==1
    assert len(lib.store.read(r["scene"])["shots"])==1


def test_shared_scene_and_recycle(studio):
    c,root,lib,bid=studio
    a,b=[make_scene(lib,bid) for _ in range(2)]
    initial=lib.store.read(a)
    ep=root+"episodes"
    one=c.post(ep,json=plan(scenes=[b,a,b])).json()
    two=c.post(ep,json=plan(scenes=[a,b])).json()
    assert one["scenes"]==[b,a]
    url=root+"scenes/"+a+"/recycle"
    assert c.post(url,json=dict(expectedRevision=1,restore=False)).is_success
    assert c.post(ep,json=plan(scenes=[a])).status_code==409
    assert c.put(ep+"/"+one["id"],json=plan(scenes=[a],expected=1)).is_success
    assert c.post(url,json=dict(expectedRevision=2,restore=True)).is_success
    assert c.delete(ep+"/"+one["id"]+"?expected=2").is_success
    assert c.get(root+"library").json()["episodes"]==[two]
    assert lib.store.read(a)=={**initial,"layoutRevision":3}
