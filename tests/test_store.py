import sqlite3
from contextlib import closing

import pytest
from fastapi import HTTPException

from backend.store import Studio, Edit, Thumbnail, Undo
from backend.demo import sample


@pytest.fixture
def db(tmp_path):
    cards = [dict(c, draft="draft"+c["id"], line="line"+c["id"], voice=c["id"]+".wav")
             for c in sample()[3:6]]
    return Studio(tmp_path / "test.sqlite3", cards)


def edit(ids=("S05","S04","S06"), groups="", rev=0, op="first", locked=False):
    return Edit(expectedRevision=rev, operationId=op,
                groups=[dict(id=g, name=g, locked=locked) for g in sorted(set(groups)-{"-"})],
                shots=[dict(id=s, groupId=g if g!="-" else None)
                       for s,g in zip(ids, groups or "-"*len(ids))])


def undo(db, rev=1, target="first"):
    return db.apply("noise", Undo(expectedRevision=rev, operationId="undo",targetChangeId=target))


def test_roundtrip_and_focus(db):
    before = db.read("noise")
    db.snapshot("noise", 0)
    result = db.apply("noise",edit())
    db = Studio(db.path)
    new = db.read("noise")
    assert new["shots"] == result["shots"]
    assert new["cards"] == before["cards"]
    assert new["snapshots"][0]["shots"] == before["shots"]
    focus = Thumbnail(expectedRevision=0,sourceLinkId="S05",mode="cover",x=20,y=10)
    db.focus("S05",focus)
    with pytest.raises(HTTPException):
        db.focus("S05",focus)
    undo(Studio(db.path))
    after = db.read("noise")
    assert after["shots"] == before["shots"]
    cards = {c["id"]: c for c in after["cards"]}
    assert cards["S05"]["focus"]["y"] == 10
    assert cards["S04"]["focus"]["y"] == 0
    assert cards["S04"]["source"] == cards["S05"]["source"]


@pytest.mark.parametrize("bad", [edit(["S04","S04","S06"]),edit(["S04","S05","OTHER"]),
                                 edit(groups="ABA"),edit(["S04"]),edit(groups="A-A")])
def test_bad_layout(db,bad):
    with pytest.raises(HTTPException) as ex:
        db.apply("noise",bad)
    assert ex.value.status_code == 422
    assert db.read("noise")["layoutRevision"] == 0


def test_replay_and_conflict(db):
    assert db.apply("noise", edit()) == db.apply("noise", edit())
    for cmd in [edit(groups="AAA"),edit(op="other")]:
        with pytest.raises(HTTPException) as ex:
            db.apply("noise",cmd)
        assert ex.value.status_code == 409
    assert db.read("noise")["layoutRevision"] == 1


def test_lock_and_restore_empty_group(db):
    db.apply("noise",edit(groups="ABB",locked=True))
    with pytest.raises(HTTPException):
        db.apply("noise",edit(groups="BBB",rev=1,op="move"))
    db.apply("noise",edit(groups="ABB",rev=1,op="unlock"))
    db.apply("noise",edit(groups="BBB",rev=2,op="merge"))
    assert len(undo(db,3,"merge")["groups"]) == 2


def test_rollback(db):
    with db.transaction(True) as conn:
        conn.execute("""CREATE TRIGGER fail BEFORE INSERT ON history
                        BEGIN SELECT RAISE(ABORT,'fail'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        db.apply("noise",edit())
    assert db.read("noise")["layoutRevision"] == 0


def test_backup_restore(db,tmp_path):
    db.apply("noise",edit())
    target = tmp_path/"restore.sqlite3"
    with closing(sqlite3.connect(db.path)) as source, closing(sqlite3.connect(target)) as dest:
        source.backup(dest)
        assert dest.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert Studio(target).read("noise") == db.read("noise")


@pytest.mark.parametrize("n",[0,1])
def test_small_scene(tmp_path,n):
    db = Studio(tmp_path/"small.db",sample()[:n])
    assert len(db.read("noise")["shots"]) == n
