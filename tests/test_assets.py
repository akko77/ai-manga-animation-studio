import io
import json
import wave

import pytest
from fastapi.testclient import TestClient

from backend.app import create_app
from tests.test_library import picture


@pytest.fixture
def catalog(tmp_path):
    app = create_app(tmp_path)
    with TestClient(app) as client:
        client.headers["X-Studio"] = "1"
        pid, other = [client.post("/api/projects", json={"name": name}).json()["id"]
                      for name in ["A", "B"]]
        yield client, f"/api/p/{pid}/assets", f"/api/p/{other}/assets", app.state.projects.resolve(pid)


def submit(client, url, kind="角色", files=(), **fields):
    data = dict(kind=kind, expected=0, name="白")
    data.update(fields)
    return client.post(url, data={"draft": json.dumps(data)}, files=[("files", f) for f in files])


def test_role_variants_and_project_isolation(catalog):
    c, url, other, _ = catalog
    role = submit(c, url).json()["id"]
    assert submit(c, other, "造型", owner=role).status_code == 422
    assert c.get(other).json() == []
    assert submit(c, url, "道具", owner=role).status_code == 422
    for k in ["造型", "造型", "音色"]:
        assert submit(c, url, k, owner=role).is_success
    assert submit(c, url, id=role, expected=1, name="白夜").is_success
    assert submit(c, url, id=role, expected=1).status_code == 409
    assert c.delete(url+"/"+role+"?expected=2").status_code == 409
    *children, parent = c.get(url).json()
    assert parent["name"] == "白夜"
    for item in children:
        assert item["owner"] == role
        assert submit(c, url, item["kind"], id=item["id"], expected=1).is_success
    assert c.delete(url+"/"+role+"?expected=1").status_code == 409
    assert c.delete(url+"/"+role+"?expected=2").is_success
    assert len(c.get(url).json()) == 3


def test_legacy_alias_is_preserved_but_not_used(catalog):
    c, url, _, lib = catalog
    with lib.store.transaction(True) as db:
        db.execute("ALTER TABLE catalog_item ADD COLUMN alias TEXT")
    uid = submit(c, url).json()["id"]
    with lib.store.transaction(True) as db:
        db.execute("UPDATE catalog_item SET alias='男主1'")
    assert submit(c, url, id=uid, expected=1, name="白夜").is_success
    assert "alias" not in c.get(url).json()[0]
    assert submit(c, url, alias="男主2").status_code == 422
    with lib.store.transaction() as db:
        assert db.execute("SELECT alias FROM catalog_item").fetchone() == ("男主1",)


def test_managed_copies_and_atomic_edits(catalog):
    c, url, other, lib = catalog
    pics = [("人设图.png", picture(color=color).file.read()) for color in ("blue","red","blue")]
    uid = submit(c, url, files=pics).json()["id"]
    item, = c.get(url).json()
    first, second = item["files"]
    assert first["name"] == second["name"] == "人设图.png"
    media = "/"+uid+"/"+first["key"]
    assert c.get(url+media).content == pics[0][1]
    assert c.get(other+media).status_code == 404
    assert submit(c, url, keep=[first["key"]]).status_code == 422
    assert submit(c, url, id=uid, expected=1, files=[pics[0],("bad.png",b"bad")]).status_code == 422
    assert c.get(url).json() == [item]
    path = lib.base/"assets"/first["key"]
    path.unlink()
    assert c.get(url+media).status_code == 404
    assert submit(c, url, id=uid, expected=1, keep=[first["key"]], files=pics[:1]).is_success
    assert path.read_bytes() == pics[0][1]
    assert c.get(url+"/"+uid+"/"+second["key"]).status_code == 404
    assert submit(c, url, "画风", files=pics).is_success
    assert len(list(path.parent.iterdir())) == 2
    assert c.delete(url+"/"+uid+"?expected=2").is_success
    assert path.exists() and c.get(url+media).status_code == 404


def test_voice_preview_and_media_validation(catalog):
    c, url, _, _ = catalog
    stream = io.BytesIO()
    with wave.open(stream,"wb") as audio:
        audio.setparams((1,2,16000,0,"NONE",""))
        audio.writeframes(bytes(32000))
    wav = ("样本.wav", stream.getvalue())
    assert submit(c, url, "音色", files=[("bad.wav",picture().file.read())]).status_code == 422
    assert submit(c, url, "背景", files=[wav]).status_code == 422
    assert submit(c, url, "音色", files=[wav]).is_success
    item, = c.get(url).json()
    resp = c.get(url+"/"+item["id"]+"/"+item["files"][0]["key"], headers={"Range":"bytes=0-9"})
    assert resp.status_code == 206 and resp.content == wav[1][:10]
    assert resp.headers["content-type"] == "audio/wav"
    assert submit(c, url, "背景", id=item["id"], expected=1).status_code == 422
