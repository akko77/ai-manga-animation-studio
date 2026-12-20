import json
import pytest
from fastapi import HTTPException

from backend.store import Studio
from backend.library import Library
from backend.scene_names import scene_list, rename, Rename, volume_label


def test_names_and_real_page_sets(tmp_path):
    store=Studio(tmp_path/"db",demo=True)
    Library(store)
    with store.transaction(True) as db:
        db.execute("INSERT INTO book VALUES ('a','Manga Vol_09','pdf','[]',100,'a')")
        db.execute("INSERT INTO book VALUES ('b','漫画 第10卷','pdf','[]',100,'b')")
        for sid in ["one","two"]:
            db.execute("INSERT INTO scene VALUES (?,0,?)",(sid,json.dumps(dict(shots=[],groups=[]))))
            db.execute("INSERT INTO scene_title VALUES (?,?)",(sid,"场景 01 · Manga Vol_09"))
            db.execute("INSERT INTO shot VALUES (?,?,?, '{}',0)",(sid,sid,json.dumps(dict(id=sid,book="a",page=52))))
        scenes=scene_list(db)
        assert [s["title"] for s in scenes[1:]]==["第09卷_P052_场景01","第09卷_P052_场景02"]
        for i,(book,n) in enumerate([("a",54),("a",54),("a",55),("a",56),("b",10)]):
            db.execute("INSERT INTO shot VALUES (?, 'one',?, '{}',0)",(str(i),json.dumps(dict(id=str(i),book=book,page=n))))
        result=scene_list(db)[1]
        assert result["sources"][0]["pages"]==[52,54,55,56]
        assert result["title"]=="第09卷_P052、P054-056 / 第10卷_P010_场景01"
    before=store.read("one")
    out=rename(store,"one",Rename(name="  夜访 ",expectedName=""))
    assert out["title"].endswith("_夜访")
    with pytest.raises(HTTPException) as conflict:
        rename(store,"one",Rename(name="旧窗口",expectedName=""))
    assert conflict.value.status_code==409
    assert rename(store,"one",Rename(name="",expectedName="夜访"))==result
    assert store.read("one")==before
    assert volume_label("无卷号的图片集")=="无卷号的图片集"
    assert volume_label("卷8.5")=="第08.5卷"
