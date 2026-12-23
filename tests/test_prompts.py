import pytest
from fastapi.testclient import TestClient

from backend.app import create_app


@pytest.fixture
def project(tmp_path):
    with TestClient(create_app(tmp_path)) as c:
        c.headers["X-Studio"]="1"
        root = "/api/p/"+c.post("/api/projects/demo").json()["id"]
        yield c, root


def draft(n=0, text="  first\n\n", parent=""):
    return dict(kind="save",expected=n,text=text,parent=parent)


def pick(n,uid,model=""):
    return dict(kind="pick",expected=n,version=uid,model=model)


def test_branch_select_and_archive(project):
    c, root = project
    url = root+"/shots/S01/prompts"
    first = c.post(url,json=draft()).json()["versions"][0]["id"]
    assert c.post(url,json=draft(0)).status_code == 409
    assert c.post(url,json=draft(1," ")).status_code == 422
    assert c.post(url,json=pick(1,first)).is_success
    state = c.post(url,json=draft(2,"second",first)).json()
    new, old = state["versions"]
    assert old["text"]=="  first\n\n" and new["parent"]==first
    assert state["picks"]=={"":first}
    assert c.post(url,json=pick(3,new["id"],"Model B")).is_success
    archive = dict(kind="archive",expected=4,version=new["id"],archived=True)
    assert c.post(url,json=archive).status_code == 409
    assert c.post(url,json=pick(4,"","Model B")).is_success
    assert c.post(url,json=dict(archive,expected=5)).is_success
    assert c.post(url,json=pick(6,new["id"])).status_code == 422
    assert c.post(url,json=dict(archive,expected=6,archived=False)).is_success
    state=c.get(root+"/scenes/noise/prompts").json()["tracks"]["S01"]
    assert state["versions"]==[new,old] and state["picks"]=={"":first}


def test_shot_isolation_and_recovery(project):
    c,root=project
    url=root+"/shots/S01/prompts"
    uid=c.post(url,json=draft()).json()["versions"][0]["id"]
    for command in [pick(0,uid),draft(0,"other",uid),dict(kind="archive",expected=0,version=uid,archived=True)]:
        assert c.post(root+"/shots/S02/prompts",json=command).status_code == 422
    assert c.post(root+"/shots/bad/prompts",json=draft()).status_code == 404
    scene=root+"/scenes/noise"
    for rev,restore in enumerate([False,True]):
        assert c.post(scene+"/recycle",json=dict(sid="S01",restore=restore,expectedRevision=rev)).is_success
        assert ("S01" in c.get(scene+"/prompts").json()["tracks"]) == restore
        if not restore:
            assert c.post(url,json=draft(1)).status_code == 404
    assert c.post(url,json=pick(1,uid)).is_success


def test_template_is_local_and_versioned(project):
    c,root=project
    url=root+"/prompt-templates"
    item=dict(name="场景",text="\n{{画面人物}}\n",expected=0)
    t=c.post(url,json=item).json()
    assert t["kind"]=="镜头正文"
    assert c.post(url,json=dict(item,kind="非法")).status_code==422
    other="/api/p/"+c.post("/api/projects",json={"name":"B"}).json()["id"]
    assert c.get(other+"/prompt-templates").json()==[]
    change=dict(item,id=t["id"],expected=1,text="new",kind="每镜结尾")
    assert c.post(other+"/prompt-templates",json=change).status_code==404
    assert c.post(url,json=change).is_success
    assert c.get(url).json()==[dict(t,kind="每镜结尾",text="new",revision=2)]
    assert c.post(url,json=change).status_code==409
    assert c.delete(url+"/"+t["id"]+"?expected=1").status_code==409
    assert c.delete(url+"/"+t["id"]+"?expected=2").is_success
    assert not c.get(root+"/scenes/noise/prompts").json()["templates"]


def test_paste_and_mix_choices(project):
    c,root=project
    url=root+"/scenes/noise/prompts"
    raw="  镜头｜（图9）\n甲\n镜头｜（图9）\n乙\n"
    rows=[dict(sid=s,expected=0,text=t) for s,t in [("S01","甲"),("S03","乙")]]
    first=c.post(url,json=dict(layout=0,raw=raw,rows=rows)).json()
    a,b=[first[s]["versions"][0] for s in ("S01","S03")]
    assert a["origin"]==b["origin"] and not first["S01"]["picks"]
    original="/prompt-imports/"+a["origin"]
    assert c.get(root+original).json()["raw"]==raw
    other="/api/p/"+c.post("/api/projects",json={"name":"other"}).json()["id"]
    assert c.get(other+original).status_code==404
    shot=root+"/shots/S01/prompts"
    c.post(shot,json=pick(1,a["id"]))
    c.post(shot,json=pick(2,a["id"],"A"))
    rows=[dict(rows[0],expected=3,text="  改\n稿 "),dict(rows[1],expected=1)]
    second=c.post(url,json=dict(layout=0,raw="  改\n稿 \n---\n乙",rows=rows)).json()
    assert second["S01"]["picks"]=={"":a["id"],"A":a["id"]}
    version,old=second["S01"]["versions"]
    assert old==a and version["text"]=="  改\n稿 " and version["origin"]!=a["origin"]
    choices=[dict(sid="S01",expected=4,version=version["id"]),dict(sid="S03",expected=2,version=b["id"])]
    assert c.post(url,json=dict(layout=0,rows=choices)).is_success
    saved=c.get(url).json()["tracks"]
    assert saved["S01"]["picks"]=={"":version["id"],"A":a["id"]}
    assert saved["S03"]["picks"]=={"":b["id"]} and not saved["S02"]["versions"]


def test_paste_is_atomic(project):
    c,root=project
    url=root+"/scenes/noise/prompts"
    a,b=[dict(sid=s,expected=0,text="稿") for s in ("S01","S02")]
    for rows,layout,status in [([a,b],1,409),([a,dict(b,expected=1)],0,409),
                               ([b,a],0,422),([a,a],0,422),([a,dict(b,sid="other")],0,422),
                               ([a,dict(b,text=" ")],0,422),([],0,422)]:
        assert c.post(url,json=dict(layout=layout,raw="稿",rows=rows)).status_code==status
    assert all(t["revision"]==0 for t in c.get(url).json()["tracks"].values())
