import json

import pytest
from fastapi.testclient import TestClient

from backend import projects
from backend.app import create_app
from backend.comparison import Mark, Pair, link, save_mark, list_reading
from backend.library import Transfer
from tests.test_library import picture, version


@pytest.fixture
def shelf(tmp_path,monkeypatch):
    app=create_app(tmp_path/"studio")
    with TestClient(app) as client:
        client.headers["X-Studio"]="1"
        pid=client.post("/api/projects",json={"name":"短篇"}).json()["id"]
        api="/api/p/"+pid+"/books/"
        def pick(path=None, target="", revision=0):
            monkeypatch.setattr(projects,"browse",lambda directory:str(path or ""))
            return client.post(api+"pick",params=dict(directory=bool(path and path.is_dir()),
                               target=target,expected=revision))
        yield client,api,pick,app.state.projects.resolve(pid)


def test_reconnect_keeps_work_and_checks_content(tmp_path,shelf):
    client,api,pick,lib=shelf
    assert pick().json() is None
    path=tmp_path/"原稿.png"
    path.write_bytes(picture().file.read())
    bid=pick(path).json()["id"]
    assert lib.upload([picture()],reference=True)==dict(id=bid,reused=True)
    assert lib.book(bid,1)[1]["external"]
    assert not list(lib.sources.iterdir())
    assert lib.available(lib.book(bid,1)[1])
    assert str(tmp_path) not in json.dumps(lib.book(bid,1)[1],ensure_ascii=False)
    lib.save(bid,1,version())
    link(lib.store,Pair(owner=bid,page=1,reference=bid,target=1,linked=True))
    save_mark(lib.store,Mark(reference=bid,target=1,zoom=1,x=0,y=0))
    links=list_reading(lib.store)
    scene=lib.transfer(bid,1,Transfer(scene="",expectedLayout=0,revision=1,newScene=True,ids=["b"]))["scene"]
    layout=lib.store.read(scene)
    moved=path.rename(tmp_path/"移动.png")
    assert client.get(api+bid+"/source").json()["missing"]==1
    assert client.get(api+bid+"/1").json()["missing"]
    assert lib.render(bid,1).is_file()
    wrong=tmp_path/"错版.png"
    wrong.write_bytes(picture(color="green").file.read())
    assert pick(wrong,bid).status_code==422
    assert client.get(api+bid+"/source").json()["missing"]==1
    assert pick(moved,bid).json()["id"]==bid
    assert pick(moved,bid).status_code==409
    assert not lib.state(bid,1)["missing"]
    assert lib.store.read(scene)==layout and list_reading(lib.store)==links
    assert len(lib.state(bid,1)["history"])==1
    assert not list(lib.sources.iterdir())


def test_folder_and_copy(tmp_path,shelf):
    client,api,pick,lib=shelf
    folder=tmp_path/"无卷号"
    folder.mkdir()
    for name,color in [("10","blue"),("2","green")]:
        (folder/(name+".png")).write_bytes(picture(color=color).file.read())
    bid=pick(folder).json()["id"]
    assert lib.book(bid,1)[1]["name"]=="无卷号/2.png"
    assert pick(folder).json()=={"id":bid,"reused":True}
    pid=api.split("/")[3]
    fresh=projects.Projects(tmp_path/"studio",None).resolve(pid)
    assert fresh.available(fresh.book(bid,2)[1])
    assert client.post(api+bid+"/copy?expected=0").json()["id"]==bid
    assert not client.get(api+bid+"/source").json()["external"]
    assert len(list(lib.sources.iterdir()))==2
    assert pick(folder).json()["reused"]
    assert not lib.book(bid,1)[1]["external"]
    moved=folder.rename(tmp_path/"改名")
    assert lib.render(bid,2).is_file()
    assert pick(moved,bid,1).status_code==200
    assert client.post(api+bid+"/copy?expected=1").status_code==409
    assert lib.book(bid,1)[1]["external"]
    assert (moved/"10.png").is_file()


def test_profile_conflict_and_project_isolation(tmp_path,shelf):
    client,api,pick,lib=shelf
    path=tmp_path/"封面.png"
    path.write_bytes(picture().file.read())
    bid=pick(path).json()["id"]
    data=dict(expected=0,title="北岛",direction="rtl",language="中文",volume="2",chapter="番外",
              tags="对白 夜晚",edition="修订版")
    assert client.patch(api+bid,json=data).json()=={"revision":1}
    assert client.patch(api+bid,json=data).status_code==409
    assert client.patch(api+bid,json={**data,"direction":"bad"}).status_code==422
    assert pick(path,bid).status_code==409
    info=client.get(api.removesuffix("books/")+"library").json()["books"][0]
    assert info["external"] and info["edition"]=="修订版"
    lib.save(bid,1,version())
    lib.transfer(bid,1,Transfer(scene="",expectedLayout=0,revision=1,newScene=True,ids=["a"]))
    assert client.get(api.removesuffix("books/")+"library").json()["scenes"][0]["prefix"]=="第02卷_番外_P001"
    pid=client.post("/api/projects",json={"name":"另一项目"}).json()["id"]
    assert client.get("/api/p/"+pid+"/books/"+bid+"/source").status_code==404
    assert client.patch(api+bid,json=dict(expected=1,title="短篇")).status_code==200
    assert client.get(api.removesuffix("books/")+"library").json()["books"][0]["volume"]==""


def test_bad_upload_and_same_name_editions(shelf):
    client,api,_,lib=shelf
    bad=client.post(api.rstrip("/"),files={"files":("坏图.png",b"invalid","image/png")})
    assert bad.status_code==422
    assert not list(lib.sources.iterdir())
    for color,edition in [("teal","初版"),("red","新版")]:
        bid=lib.upload([picture("北岛.png",color)])["id"]
        assert client.patch(api+bid,json=dict(expected=0,title="北岛",edition=edition)).is_success
    rows=client.get(api.removesuffix("books/")+"library").json()["books"]
    assert [b["edition"] for b in rows]==["新版","初版"]
    assert len(list(lib.sources.iterdir()))==2
