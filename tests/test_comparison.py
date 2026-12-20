import io
import struct

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image
from pydantic import ValidationError

from backend.comparison import Mark, Pair, link, list_reading, save_mark
from backend.library import Library, Studio


def scanned_book(encrypted=False):
    header = bytearray(78)
    header[60:68] = b"BOOKMOBI"
    info = bytearray(112)
    info[16:20] = b"MOBI"
    info[13] = int(encrypted)
    info[111] = 1
    records = [info]
    for size, color in [((420,640),"red"), ((90,120),"green"), ((410,620),"blue")]:
        stream = io.BytesIO()
        Image.new("RGB",size,color).save(stream,"PNG")
        records.append(stream.getvalue())
    header[76:78] = struct.pack(">H",len(records))
    offset = 78 + len(records)*8
    for record in records:
        header.extend(struct.pack(">II",offset,0))
        offset += len(record)
    return bytes(header) + b"".join(records)


def test_image_catalog_and_import(tmp_path):
    lib = Library(Studio(tmp_path/"test.db"))
    lib.library = tmp_path/"shelf"
    path = lib.library/"sub"/"卷01.mobi"
    path.parent.mkdir(parents=True)
    path.write_bytes(scanned_book())
    assert lib.catalog() == {"sub/卷01.mobi":path}
    bid = lib.register([(path.name,path)])["id"]
    assert lib.upload([UploadFile(io.BytesIO(path.read_bytes()), filename=path.name)])["id"] == bid
    with Image.open(lib.render(bid,2)) as im:
        assert im.size == (410,620)
        assert im.getpixel((0,0)) == (0,0,255)
    with pytest.raises(HTTPException):
        lib.render(bid,3)
    for content in [scanned_book(True), scanned_book()[:80], b"garbage"]:
        path.write_bytes(content)
        with pytest.raises(HTTPException) as exc:
            lib.register([(path.name,path)])
        assert exc.value.status_code == 422


def test_upgrade_and_reading_boundaries(tmp_path):
    path = tmp_path/"test.db"
    store = Studio(path,demo=True)
    lib = Library(store)
    book = lib.upload([UploadFile(io.BytesIO(scanned_book()),filename="book.mobi")])["id"]
    with store.transaction(True) as db:
        db.execute("DROP TABLE reading_pair")
        db.execute("DROP TABLE reading_bookmark")
        db.execute("PRAGMA user_version=2")
    before = set(tmp_path.glob("before-library-*"))
    original = store.read("noise")
    Library(Studio(path))
    backup, = set(tmp_path.glob("before-library-*")) - before
    with Studio(backup).transaction() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 2
    with store.transaction() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 4
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    pair = dict(owner=book,page=1,reference=book,target=2,linked=True)
    for changes in [{},{},{"target":1},{"page":2},{"owner":"sample","page":34}]:
        link(store, Pair(**(pair|changes)))
    assert len(list_reading(store)["pairs"]) == 4
    for changes in [{"target":3},{"page":3},{"owner":"unknown"},{"owner":"sample"}]:
        with pytest.raises(HTTPException):
            link(store, Pair(**(pair|changes)))
    link(store, Pair(**(pair|{"linked":False})))
    data = dict(reference=book,target=2,zoom=2.5,x=.25,y=.9,note="伏笔")
    uid = save_mark(store,Mark(**data))
    with pytest.raises(ValidationError):
        Mark(**(data|{"x":2}))
    with pytest.raises(HTTPException):
        save_mark(store,Mark(**(data|{"target":3})))
    restored = list_reading(Library(Studio(path)).store)
    assert restored["marks"] == [dict(id=uid,label="",**data)]
    assert len(restored["pairs"]) == 3
    assert store.read("noise") == original


def test_upgrade_existing_relationship_and_edit(tmp_path):
    store = Studio(tmp_path/"v3.db")
    lib = Library(store)
    book = lib.upload([UploadFile(io.BytesIO(scanned_book()),filename="book.mobi")])["id"]
    before = lib.book(book,1)
    path = tmp_path/"renamed.mobi"
    path.write_bytes(scanned_book())
    assert lib.register([(path.name,path)],reference=True)["id"] == book
    assert lib.book(book,1) == before
    mark = Mark(reference=book,target=1,zoom=1,x=0,y=0,note="独立书签")
    uid = save_mark(store,mark)
    with store.transaction(True) as db:
        db.execute("DROP TABLE reading_pair")
        db.execute("""CREATE TABLE reading_pair(owner TEXT,page INTEGER,reference TEXT REFERENCES book(id),
                    target INTEGER,UNIQUE(owner,page,reference,target))""")
        db.execute("INSERT INTO reading_pair VALUES (?,1,?,2)",(book,book))
        db.execute("PRAGMA user_version=3")
    Library(Studio(store.path))
    key = dict(owner=book,page=1,reference=book,target=2)
    assert list_reading(store)["pairs"] == [dict(**key,category="",note="")]
    link(store,Pair(**key,linked=True,category="自定义",note="初稿"))
    link(store,Pair(**key,linked=True,note="第二稿"))
    link(store,Pair(**key,linked=True))
    assert list_reading(store)["pairs"] == [dict(**key,category="自定义",note="第二稿")]
    with pytest.raises(ValidationError):
        Pair(**key,linked=True,category="a"*61)
    link(store,Pair(**key,linked=False))
    assert list_reading(store)==dict(pairs=[],marks=[dict(id=uid,**mark.model_dump())])
