"""Reversible removals, scoped to the current project and layout revision."""
import json

from fastapi import HTTPException
from pydantic import Field

from .scene_names import scene_list
from .store import StrictModel, members


class Change(StrictModel):
    expectedRevision: int = Field(ge=0)
    sid: str = ""
    restore: bool


def items(store):
    with store.transaction() as db:
        scenes = {s["id"]: s for s in scene_list(db, include_deleted=True)}
        result = []
        for scene, sid, source, count in db.execute("""
            SELECT r.scene,r.sid,json_extract(s.content,'$.source'),json_array_length(c.body,'$.shots')
            FROM recycle r JOIN scene c ON c.id=r.scene
            LEFT JOIN shot s ON s.id=r.sid AND s.scene=r.scene
            WHERE r.sid='' OR NOT EXISTS (SELECT 1 FROM recycle WHERE scene=r.scene AND sid='')
            ORDER BY r.rowid DESC
        """):
            info = scenes[scene]
            result.append(dict(scene=scene, title=info["title"], revision=info["revision"],
                               sid=sid, source=source, count=count))
        return result


def remove_shot(layout, sid, gaps):
    shots = layout["shots"]
    index = next((i for i,s in enumerate(shots) if s["id"] == sid), None)
    if index is None:
        raise HTTPException(404, "找不到当前镜头")
    gid = shots[index]["groupId"]
    group = next((g for g in layout["groups"] if g["id"] == gid), None)
    if group and group["locked"]:
        raise HTTPException(422, "请先解锁动作组，再删除镜头")
    shots.pop(index)
    if group and not members(layout, gid):
        layout["groups"].remove(group)
    # Count hidden slots too, so consecutive deletions can be restored in any order.
    for gap in gaps:
        if gap > index:
            break
        index += 1
    return dict(index=index, group=group)


def restore_shot(layout, sid, pos, gaps):
    shots = layout["shots"]
    ids = [s["id"] for s in shots]
    index = min(pos["index"] - gaps.index(pos["index"]), len(ids))

    # Keep a surviving group contiguous, even after other shots have moved.
    saved = pos["group"]
    gid = saved and saved["id"]
    group = next((g for g in layout["groups"] if g["id"] == gid), None)
    if group and not group["locked"]:
        span = members(layout, gid)
        index = max(ids.index(span[0]), min(index, ids.index(span[-1])+1))
    else:
        if group:
            gid = None
        elif saved:
            layout["groups"].append(saved)
        if 0 < index < len(shots) and shots[index-1]["groupId"] and (
                shots[index-1]["groupId"] == shots[index]["groupId"]):
            index = len(shots)
    shots.insert(index, dict(id=sid, groupId=gid))


def change(store, scene, command):
    sid = command.sid
    with store.transaction(True) as db:
        revision, layout = store.current(db, scene, include_deleted=command.restore and not sid)
        store.check(revision, command.expectedRevision)
        key = (scene, sid)
        if sid:
            gaps = [i for i, in db.execute("""
                SELECT json_extract(position,'$.index') FROM recycle
                WHERE scene=? AND sid!='' ORDER BY 1""", (scene,))]
        if command.restore:
            row = db.execute("SELECT position FROM recycle WHERE scene=? AND sid=?", key).fetchone()
            if not row:
                raise HTTPException(409, "回收站已变化，请刷新")
            if sid:
                restore_shot(layout, sid, json.loads(row[0]), gaps)
            db.execute("DELETE FROM recycle WHERE scene=? AND sid=?", key)
        else:
            pos = remove_shot(layout, sid, gaps) if sid else None
            db.execute("INSERT INTO recycle VALUES (?,?,?)", (*key, json.dumps(pos)))
        db.execute("UPDATE scene SET revision=revision+1,body=coalesce(?,body) WHERE id=?",
                   (json.dumps(layout) if sid else None, scene))
        return {"revision": revision+1}
