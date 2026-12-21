import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.library import Transfer
from tests.test_assets import submit
from tests.test_library import picture, version


@pytest.fixture
def project(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as c:
        c.headers["X-Studio"] = "1"
        pid = c.post("/api/projects",json={"name":"台本"}).json()["id"]
        yield c, f"/api/p/{pid}/lines", app.state.projects.resolve(pid)


def test_import_preserves_raw_and_never_infers_links(project):
    c, url, _ = project
    raw = "  白：再见。\r\n  またね。\r\n\r\n ？ \r\n青[困惑]：什么？\r\n> 何？\r\n白：再见。\r\n"
    body = dict(name="对白.txt",raw=raw)
    rows = c.post(url+"/preview",json=body).json()
    assert [(r["first"],r["last"]) for r in rows] == [(1,2),(4,4),(5,6),(7,7)]
    assert rows[1]["line"]["kind"] == "待整理"
    assert rows[2]["line"]["emotion"] == "困惑"
    assert not c.get(url).json()["items"]
    assert c.post(url+"/import",json=body).json()["count"] == 4
    items = c.get(url).json()["items"]
    assert all(not i["line"]["role"] and not i["line"]["pages"] and not i["line"]["shots"] for i in items)
    old = items[0]
    assert old["line"]["text"] == "またね。"
    assert old["line"]["translations"] == [{"text":"再见。","language":"中文"}]
    change = dict(id=old["id"],expected=1,line=dict(old["line"],text="明日。"))
    assert c.post(url,json=change).is_success
    assert c.post(url,json=change).status_code == 409
    h = c.get(url+"/"+old["id"]+"/history").json()
    assert h["raw"] == raw and h["versions"][0]["line"] == old["line"]
    assert c.post(url+"/import",json={"raw":"  \n"}).status_code == 422
    assert c.post(url+"/preview",json=dict(body,paired=False)).json()[1]["line"]["kind"] == "待整理"
    assert c.post(url+"/preview",json=dict(body,useSecond=False)).json()[0]["line"]["text"] == "再见。"


def test_reorder_archive_and_restore(project):
    c, url, _ = project
    def snapshot():
        items = c.get(url).json()["items"]
        live = [i for i in items if not i["archived"]]
        assert [i["position"] for i in live] == list(range(1,len(live)+1))
        return "".join(i["line"]["text"] for i in live)
    a,b,d = [c.post(url,json=dict(expected=0,line={"text":t})).json()["id"] for t in "ABD"]
    assert c.post(url,json=dict(expected=0,line=dict(text="C",kind="音效"),move=3)).is_success
    assert snapshot() == "ABCD"
    change = dict(id=d,line={"text":"D"},expected=1)
    assert c.post(url,json=dict(change,move=5)).status_code == 422
    assert snapshot() == "ABCD"
    assert c.post(url,json=dict(change,move=1)).is_success
    assert snapshot() == "DABC"
    assert c.post(url,json=dict(id=b,line={"text":"B"},expected=1,archived=True)).is_success
    assert snapshot() == "DAC"
    assert c.post(url,json=dict(id=b,line={"text":"B"},expected=2)).is_success
    assert snapshot() == "DACB"
    assert c.post(url,json=dict(change,expected=2,move=4)).is_success
    assert snapshot() == "ACBD"


def test_links_follow_shots_and_roles(project):
    c, url, lib = project
    bid = lib.upload([picture(),picture("2.png","red")])["id"]
    lib.save(bid,1,version())
    result = lib.transfer(bid,1,Transfer(scene="",revision=1,expectedLayout=0,newScene=True,ids=["a","b"]))
    shots, scene = result["ids"], result["scene"]
    assets = url[:-5]+"assets"
    role = submit(c,assets).json()["id"]
    line = dict(text="Look!",language="English",role=role,offscreen=True,emotion="惊讶",
                pages=[dict(book=bid,page=i) for i in (1,2)],shots=shots,
                translations=[dict(language="中文",text="看！"),dict(language="日语",text="見て！")])
    uid = c.post(url,json=dict(expected=0,line=line)).json()["id"]
    assert c.delete(assets+"/"+role+"?expected=1").status_code == 409
    assert submit(c,assets,id=role,expected=1,name="新名字").is_success
    data = c.get(url).json()
    assert data["roles"] == [dict(id=role,name="新名字")]
    assert data["items"][0]["line"]["shots"] == shots
    assert c.post(url,json=dict(expected=0,line=dict(line,pages=[dict(book=bid,page=3)]))).status_code == 404
    pid = c.post("/api/projects",json={"name":"B"}).json()["id"]
    other = f"/api/p/{pid}/lines"
    for key in ["role","shots","pages"]:
        assert c.post(other,json=dict(expected=0,line={"text":"x",key:line[key]})).status_code >= 400
    assert c.get(other+"/"+uid+"/history").status_code == 404
    assert not c.get(other).json()["items"]
    recycle = url[:-5]+"scenes/"+scene+"/recycle"
    assert c.post(recycle,json=dict(sid=shots[0],restore=False,expectedRevision=1)).is_success
    assert len(c.get(url).json()["shots"]) == 1
    assert c.post(url,json=dict(expected=0,line=line)).status_code == 422
    assert c.post(url,json=dict(id=uid,expected=1,line=dict(line,subtitle="看"))).is_success
    assert c.post(recycle,json=dict(sid=shots[0],restore=True,expectedRevision=2)).is_success
    assert c.get(url).json()["items"][0]["line"]["shots"] == shots
