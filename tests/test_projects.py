import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from pathlib import Path

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.projects import Creation, Open, Projects, Settings
from backend.migration import readonly
from backend.library import Library, Studio, digest, Transfer
from backend.comparison import Mark, Pair, link, save_mark, list_reading
from tests.test_library import picture, version


@pytest.fixture
def hub(tmp_path):
    return Projects(tmp_path, tmp_path/"tools.local.json")


def test_empty_and_independent_projects(hub):
    a,b=[hub.create(Creation(name="同名 项目")) for _ in range(2)]
    assert a["id"]!=b["id"] and a["path"]!=b["path"]
    assert a["shot"]==a["scene"]==a["book"]==0
    assert not (hub.home/"studio.sqlite3").exists()
    left,right=hub.resolve(a["id"]),hub.resolve(b["id"])
    assert left.library is None and right.library is None
    bid=left.upload([picture()])["id"]
    other=right.upload([picture()])["id"]
    assert left.render(bid,1).parent!=right.render(other,1).parent
    with pytest.raises(HTTPException):
        right.render(bid,1)
    left.save(bid,1,version())
    data=left.transfer(bid,1,Transfer(scene="",revision=1,expectedLayout=0,ids=["a"],newScene=True))
    assert not right.state(other,1)["history"]
    assert right.media(data["ids"][0]) is None
    link(left.store,Pair(owner=bid,page=1,reference=bid,target=1,linked=True))
    assert not list_reading(right.store)["pairs"]
    assert hub.edit(a["id"],Settings(name="新名称"))["path"]==a["path"]
    reopened=Projects(hub.home,hub.config).resolve(a["id"])
    assert reopened.store.read(data["scene"])["shots"][0]["id"]==data["ids"][0]


def test_move_duplicate_id_and_unknown_version(hub,tmp_path):
    a=hub.create(Creation(name="短篇"))
    path=Path(a["path"])
    lib=hub.resolve(a["id"])
    bid=lib.upload([picture()])["id"]
    duplicate=tmp_path/"duplicate"
    shutil.copytree(path,duplicate)
    with pytest.raises(HTTPException,match="相同项目"):
        hub.open(Open(path=str(duplicate)))
    new=tmp_path/"新位置"
    path.rename(new)
    assert not hub.recent()[0]["available"]
    assert hub.open(Open(path=str(new/"project.json"),expected=a["id"]))["id"]==a["id"]
    assert hub.resolve(a["id"]).render(bid,1).is_file()
    info=new/"project.json"
    info.write_text(json.dumps(dict(format=91,id=a["id"])))
    with pytest.raises(HTTPException,match="版本"):
        hub.open(Open(path=str(new)))


def test_migrate_with_review_and_history(hub):
    src=hub.home/"studio.sqlite3"
    old=Library(Studio(src,demo=True))
    bid=old.upload([picture()])["id"]
    old.save(bid,1,version())
    r=old.transfer(bid,1,Transfer(scene="",revision=1,expectedLayout=0,ids=["b"],newScene=True))
    old.store.snapshot(r["scene"],1)
    link(old.store,Pair(owner=bid,page=1,reference=bid,target=1,linked=True,note="回看"))
    save_mark(old.store,Mark(reference=bid,target=1,zoom=1,x=0,y=0))
    before=digest(src)
    ready=hub.create(Creation(name="迁移"),"legacy")
    assert not hub.recent() and ready["review"]["counts"]["shot"]==12
    assert hub.open(Open(path=ready["path"]))["review"]==ready["review"]
    assert not hub.recent()
    opened=hub.open(Open(path=ready["path"],expected=ready["id"],confirm=True))
    new=hub.resolve(opened["id"])
    assert new.store.read(r["scene"])==old.store.read(r["scene"])
    assert new.state(bid,1)==old.state(bid,1)
    assert list_reading(old.store)==list_reading(new.store)
    assert new.media(r["ids"][0]).is_file()
    assert new.file_path(new.book(bid,1)[1]).parent==new.sources
    assert digest(src)==before
    with readonly(src) as db, readonly(new.base/"backups/before-migration.sqlite3") as backup:
        assert list(db.iterdump())==list(backup.iterdump())
    assert hub.create(Creation(name="迁移"),"legacy")["path"]!=opened["path"]


def test_migration_failure_and_missing_original(hub,monkeypatch):
    old=Library(Studio(hub.home/"studio.sqlite3"))
    bid=old.upload([picture()])["id"]
    old.render(bid,1)
    Path(old.book(bid,1)[1]["path"]).rename(hub.home/"held.png")
    with monkeypatch.context() as patch:
        def fail(*args):
            raise OSError("interrupted")
        patch.setattr("backend.migration.copy_checked",fail)
        with pytest.raises(OSError):
            hub.create(Creation(name="失败"),"legacy")
    assert not hub.recent() and not list(hub.default.glob("*/project.json"))
    pending=hub.create(Creation(name="缺文件"),"legacy")
    assert pending["review"]["missing"] and pending["review"]["cached"]==1
    hub.open(Open(path=pending["path"],expected=pending["id"],confirm=True))
    lib=hub.resolve(pending["id"])
    assert lib.render(bid,1).is_file()
    assert lib.upload([picture()])["id"]==bid
    assert lib.available(lib.book(bid,1)[1])


def test_explicit_project_required_and_forget(tmp_path):
    with TestClient(create_app(tmp_path)) as client:
        payload=client.get("/api/projects").json()
        assert payload["items"]==[] and not payload["legacy"]
        assert client.post("/api/projects",json={"name":"A"}).status_code==403
        client.headers["X-Studio"]="1"
        assert client.get("/api/library").status_code==404
        a=client.post("/api/projects",json={"name":"A"}).json()
        assert client.get("/api/p/"+a["id"]+"/library").json()["books"]==[]
        client.delete("/api/projects/"+a["id"])
        assert not client.get("/api/projects").json()["items"]
        assert (Path(a["path"])/"project.sqlite3").exists()
        assert client.post("/api/projects/open",json={"path":a["path"]}).json()["id"]==a["id"]


def test_late_detection_keeps_project_binding(tmp_path,monkeypatch):
    app=create_app(tmp_path)
    hub=app.state.projects
    a,b=[hub.create(Creation(name=k))["id"] for k in ("A","B")]
    first=hub.resolve(a)
    bid=first.upload([picture()])["id"]
    arrived,release=Event(),Event()

    def delayed(self,book,n):
        arrived.set()
        assert release.wait(5)
        return {"image":self.render(book,n).name,"project":self.base.name}

    monkeypatch.setattr(Library,"detect",delayed)
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=1) as pool:
        client.headers["X-Studio"]="1"
        task=pool.submit(client.post,f"/api/p/{a}/books/{bid}/1/detect")
        assert arrived.wait(5)
        try:
            assert client.post(f"/api/projects/{b}/enter").is_success
            assert client.get(f"/api/p/{b}/books/{bid}/1").status_code==404
        finally:
            release.set()
        assert task.result().json()["project"]==first.base.name
        assert not list(hub.resolve(b).cache.iterdir())


@pytest.mark.parametrize("titles",[
    ["Original Vol_01","Translation Vol_02"],["中文原稿"],["短篇"]
])
def test_manual_workflow_without_tools(hub,titles):
    pid=hub.create(Creation(name=titles[0]))["id"]
    lib=hub.resolve(pid)
    ids=[]
    for i,title in enumerate(titles):
        images=[picture(title+"/1.png",("red","green")[i])]
        if title!="短篇":
            images.append(picture(title+"/2.png"))
        ids.append(lib.upload(images)["id"])
    owner=ids[0]
    lib.save(owner,1,version())
    shot=lib.transfer(owner,1,Transfer(scene="",revision=1,expectedLayout=0,ids=["a","b"],newScene=True))
    link(lib.store,Pair(owner=owner,page=1,reference=ids[-1],target=1,linked=True))
    save_mark(lib.store,Mark(reference=ids[-1],target=1,zoom=1,x=0,y=0))
    reopened=Projects(hub.home,hub.config).resolve(pid)
    assert reopened.store.read(shot["scene"])["shots"][0]["id"]==shot["ids"][0]
    assert reopened.render(ids[-1],1).is_file()
    assert list_reading(reopened.store)["marks"][0]["reference"]==ids[-1]
    assert list_reading(reopened.store)["pairs"][0]["owner"]==owner
