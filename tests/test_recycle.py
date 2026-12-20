import pytest
from fastapi import HTTPException

from backend.library import Library, Transfer
from backend.recycle import Change, change, items
from backend.scene_names import scene_list
from backend.store import Edit, Studio, Thumbnail
from tests.test_library import picture, version


def apply(store, rev, sid="", restore=False, scene="noise"):
    return change(store, scene, Change(expectedRevision=rev, sid=sid, restore=restore))


def test_scene_and_shot_roundtrip(tmp_path):
    store = Studio(tmp_path/"project.db", demo=True)
    Library(store)
    store.snapshot("noise", 0)
    initial = store.read("noise")
    apply(store, 0, "S11")
    assert len(store.read("noise")["cards"]) == 10
    with store.transaction() as db:
        assert scene_list(db)[0]["sources"][0]["pages"] == [34,35]
    with pytest.raises(HTTPException) as conflict:
        apply(store, 0)
    assert conflict.value.status_code == 409
    apply(store, 1)
    store = Studio(store.path)
    with store.transaction() as db:
        assert not scene_list(db)
    assert [r["sid"] for r in items(store)] == [""]
    with pytest.raises(HTTPException):
        store.read("noise")
    with pytest.raises(HTTPException):
        apply(store, 2, "S11", True)
    with pytest.raises(HTTPException):
        store.focus("S04", Thumbnail(sourceLinkId="S04", expectedRevision=0, mode="cover", x=1, y=1))
    apply(store, 2, restore=True)
    assert items(store)[0]["sid"] == "S11"
    apply(store, 3, "S11", True)
    assert not items(store)
    assert store.read("noise") == {**initial, "layoutRevision":4}


def test_empty_scene_remains_editable(tmp_path):
    store = Studio(tmp_path/"db")
    lib = Library(store)
    bid = lib.upload([picture()])["id"]
    lib.save(bid, 1, version())
    def add(scene="", rev=0, replace=None):
        return lib.transfer(bid, 1, Transfer(scene=scene, revision=1, expectedLayout=rev,
                            newScene=not scene, replace=replace, ids=["a"]))
    first, second = add(), add()
    key = first["scene"]
    shot = first["ids"][0]
    with store.transaction() as db:
        title = scene_list(db)[1]["title"]
    apply(store, 1, scene=key)
    with store.transaction() as db:
        assert scene_list(db)[0]["title"] == title
    apply(store, 2, restore=True, scene=key)
    apply(store, 3, shot, scene=key)
    assert not store.read(key)["shots"]
    with pytest.raises(HTTPException):
        add(key, 4, shot)
    extra = add(key, 4)
    apply(store, 5, shot, True, key)
    assert [s["id"] for s in store.read(key)["shots"]] == [shot, extra["ids"][0]]
    assert lib.media(shot).is_file()
    assert len(list(lib.crops.glob("*.png"))) == 1
    assert len(lib.state(bid, 1)["history"]) == 1
    assert store.read(second["scene"])["layoutRevision"] == 1


@pytest.mark.parametrize("order", ["654", "456", "546"])
def test_group_lock_restore_and_reordering(tmp_path, order):
    store = Studio(tmp_path/"db", demo=True)
    apply(store, 0, "S02")
    state = store.read("noise")
    state["groups"][0]["locked"] = True
    store.apply("noise", Edit(expectedRevision=1, operationId="lock",
                              shots=state["shots"], groups=state["groups"]))
    with pytest.raises(HTTPException, match="解锁"):
        apply(store, 2, "S03")
    apply(store, 2, "S02", True)
    assert store.read("noise")["shots"][-1] == dict(id="S02",groupId=None)
    initial = store.read("noise")
    for rev, sid in enumerate(["S04","S05","S06"],3):
        apply(store, rev, sid)
    assert len(store.read("noise")["groups"]) == 2
    for rev, number in enumerate(order,6):
        apply(store, rev, "S0"+number, True)
    result = store.read("noise")
    assert result["shots"] == initial["shots"]
    assert sorted(result["groups"], key=lambda g:g["id"]) == initial["groups"]
