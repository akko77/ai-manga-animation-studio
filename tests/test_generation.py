from tests.test_materials import project, edit
from tests.test_assets import submit
from tests.test_prompts import draft
from backend.library import Transfer


def plan(shots, **fields):
    body = dict(profile="updream",shots=shots,picks={},aliases={},labels={})
    body.update(fields)
    return dict(layout=1,revision=0,body=body)


def test_cast_and_scene_isolation(project):
    c,root,lib,bid,scene,(a,b) = project
    base = root+"/scenes/"+scene
    url = base+"/batches"
    x,y = [submit(c,root+"/assets",name=name).json()["id"] for name in ["甲","乙"]]
    assert c.put(base+"/materials/"+a,json=edit(people=[dict(role=x,visible=True),dict(role=y)])).is_success
    for fields in [dict(role=y,offscreen=True),dict(speaker="旅人"),dict(speaker="风",kind="音效")]:
        assert c.post(root+"/lines",json=dict(expected=0,line=dict(text="台词",shots=[b],**fields))).is_success
    cast = c.get(url).json()["people"]
    assert list(cast[a])==[x] and cast[a][x]["visible"]
    assert cast[b][y]["off"] and cast[b][y]["speaks"] and "speaker:风" not in cast[b]
    assert c.post(url,json=plan([a])).status_code==422
    aliases = {x:"角色1",y:"角色1","speaker:旅人":"旅人"}
    assert c.post(url,json=plan([a,b],aliases=aliases)).status_code==422
    aliases[y]="角色2"
    saved = c.post(url,json=plan([b,a],aliases=aliases)).json()
    assert saved["body"]["aliases"]==aliases
    other = lib.transfer(bid,2,Transfer(scene="",revision=1,expectedLayout=0,newScene=True,ids=["a"]))
    path = root+"/scenes/"+other["scene"]+"/batches"
    assert not c.get(path).json()["batches"]
    assert c.post(path,json=plan([a])).status_code==422
    assert c.post(path,json=dict(plan(other["ids"]),id=saved["id"],revision=1)).status_code==404
    assert c.delete(path+"/"+saved["id"]+"?revision=1").status_code==404
    assert c.get(url).json()["batches"]==[saved]


def test_rules_and_versions(project):
    c,root,lib,bid,scene,(a,b) = project
    base = root+"/scenes/"+scene
    url = base+"/batches"
    rules = root+"/generation-profiles"
    info = c.get(url).json()
    preset = info["profiles"][0]["body"]
    assert preset==dict(platform="Updream",model="HappyWan",pattern="[{文件名}]",images=25,audio=5,seconds=45,chars=20000)
    rule = dict(preset,platform="B",pattern="图{序号}",audio=0)
    for invalid in [dict(rule,pattern="x"),dict(rule,images=-1),preset]:
        assert c.post(rules,json=dict(revision=0,body=invalid)).status_code==422
    saved = c.post(rules,json=dict(revision=0,body=rule)).json()
    pid = saved["id"]
    assert c.post(rules,json=saved).is_success
    assert c.post(rules,json=saved).status_code==409
    uri = root+"/shots/"+a+"/prompts"
    versions = [c.post(uri,json=draft(i,text=str(i))).json()["versions"][0]["id"] for i in range(2)]
    before = c.get(base+"/prompts").json()
    picks = {"updream":{a:versions[0]},pid:{a:versions[1]}}
    for bad in [plan([a,a]),plan([a],seconds=0),plan([a],profile="absent"),plan([b],picks=picks),
                plan([a,b],picks={pid:{b:versions[1]}}),plan([a],labels={b:"wrong"})]:
        assert c.post(url,json=bad).status_code==422
    result = c.post(url,json=plan([b,a],seconds=46,picks=picks)).json()
    assert c.get(url).json()["batches"]==[result]
    assert c.delete(rules+"/"+pid+"?revision=2").status_code==409
    assert c.get(base+"/prompts").json()==before
    assert [s["id"] for s in lib.store.read(scene)["shots"]]==[a,b]
    assert c.delete(url+"/"+result["id"]+"?revision=1").is_success
    assert c.delete(rules+"/"+pid+"?revision=2").is_success


def test_batch_conflicts_and_recycle(project):
    c,root,lib,bid,scene,(a,b) = project
    base = root+"/scenes/"+scene
    url = base+"/batches"
    first = c.post(url,json=plan([a,b])).json()
    retry = dict(plan([a]),id=first["id"],revision=1)
    assert c.post(url,json=retry).is_success
    assert c.post(url,json=retry).status_code==409
    assert c.delete(url+"/"+first["id"]+"?revision=1").status_code==409
    assert c.post(base+"/recycle",json=dict(sid=a,restore=False,expectedRevision=1)).is_success
    assert c.post(url,json=plan([b])).status_code==409
    assert c.post(url,json=dict(plan([a]),layout=2)).status_code==422
    assert c.get(url).json()["batches"][0]["body"]["shots"]==[a]
