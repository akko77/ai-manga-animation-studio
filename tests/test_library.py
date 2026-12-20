import io
import json
from pathlib import Path

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image

from backend.library import Library, Studio, Transfer, PageEdit, digest


def picture(name="1.png",color="blue"):
    stream=io.BytesIO()
    Image.new("RGB",(240,360),color).save(stream,format="PNG")
    stream.seek(0)
    return UploadFile(filename=name,file=stream)


def version(n=0,**kwargs):
    return PageEdit(expected=n,status="done",boxes=[dict(id="a",x=0,y=0,r=1,b=.5,**kwargs),
                                                 dict(id="b",x=0,y=.5,r=1,b=1)])


@pytest.fixture
def lib(tmp_path):
    return Library(Studio(tmp_path/"test.db",demo=True))


def test_migrate(tmp_path):
    store=Studio(tmp_path/"test.db",demo=True)
    store.snapshot("noise",0)
    initial=store.read("noise")
    Library(store)
    backup,=tmp_path.glob("before-library*")
    assert Studio(backup).read("noise")==initial
    assert Studio(store.path).read("noise")==initial


def test_folder_and_versions(lib):
    def batch():
        return [picture('volume/10.png','red'),picture('volume/2.png')]
    bid=lib.upload(batch())['id']
    assert lib.upload(batch())==dict(id=bid,reused=True)
    assert lib.book(bid,1)[1]['name']=='volume/2.png'
    assert lib.book(bid,2)[1]['name']=='volume/10.png'
    with pytest.raises(HTTPException):
        lib.render(bid,3)
    lib.save(bid,1,version())
    with pytest.raises(HTTPException) as ex:
        lib.save(bid,1,version())
    assert ex.value.status_code==409
    rerun=version(1)
    rerun.boxes.reverse()
    lib.save(bid,1,rerun)
    history=lib.state(bid,1)['history']
    assert [v['boxes'][0]['id'] for v in history]==['b','a']


def test_reuse_replace_and_recover(lib):
    bid=lib.upload([picture()])['id']
    path=Path(lib.book(bid,1)[1]['path'])
    original=digest(path)
    lib.save(bid,1,version())

    def send(rev,layout,scene,ids,**args):
        return lib.transfer(bid,1,Transfer(revision=rev,expectedLayout=layout,
                              scene=scene,ids=ids,**args))

    result=send(1,0,"noise",["b","a"],newScene=True)
    scene=result["scene"]
    first,second=result["ids"]
    third=send(1,1,scene,["a"])["ids"][0]
    assert lib.media(first)==lib.media(third)!=lib.media(second)
    assert lib.store.read(scene)["cards"][0]["panel"]["id"]=='a'
    previous=lib.media(first)
    changed=version(1)
    changed.boxes[0].r=.6
    lib.save(bid,1,changed)
    with pytest.raises(HTTPException):
        send(1,2,scene,["a"],replace=first)
    with pytest.raises(HTTPException):
        send(2,1,scene,["a"],replace=first)
    send(2,2,scene,["a"],replace=first)
    assert lib.media(first)!=previous and lib.media(third)==previous
    assert previous.exists() and original==digest(path)
    assert len(lib.store.read(scene)["shots"])==3
    assert len(lib.store.read("noise")["shots"])==11
    with lib.store.transaction() as db:
        old=json.loads(db.execute("SELECT content FROM source_history WHERE shot=?",(first,)).fetchone()[0])
    assert old['sourceRevision']==1


def test_pdf(lib,tmp_path):
    p=tmp_path/"demo.pdf"
    Image.new('RGB',(140,200),'white').save(p,save_all=True,
                                        append_images=[Image.new('RGB',(200,140),'green')])
    bid=lib.register([(p.name,p)])['id']
    with Image.open(lib.render(bid,2)) as page:
        assert page.width>page.height
    with pytest.raises(HTTPException):
        lib.detect(bid,1)
    with pytest.raises(HTTPException):
        lib.upload([UploadFile(filename="not.pdf",file=io.BytesIO(b"invalid"))])


def test_invalid_and_changed_source(lib,tmp_path):
    p=tmp_path/'shot.png'
    p.write_bytes(picture().file.read())
    bid=lib.register([(p.name,p)])['id']
    p.write_bytes(b'changed')
    with pytest.raises(HTTPException):
        lib.render(bid,1)
    with pytest.raises(ValueError):
        PageEdit(expected=0,status='done',boxes=[dict(id='q',x=.5,y=0,r=.2,b=1)])
    edit=version()
    edit.boxes[1].id='a'
    with pytest.raises(HTTPException):
        lib.save(bid,1,edit)
