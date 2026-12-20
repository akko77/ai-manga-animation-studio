"""Build scene names from current source pages without editing stored layouts."""
import re
from itertools import groupby

from fastapi import HTTPException
from pydantic import Field

from .store import StrictModel
from .demo import LABELS


class Rename(StrictModel):
    name: str = Field(max_length=80)
    expectedName: str


def volume_label(title):
    found = re.search(r"(?:vol(?:ume)?\.?|卷)\s*[_ -]*(\d+(?:\.\d+)?)|(?:第\s*)?(\d+(?:\.\d+)?)\s*卷", title, re.I)
    if not found:
        return title
    num = found[1] or found[2]
    whole, dot, decimal = num.partition(".")
    return f"第{whole.zfill(2)}{dot}{decimal}卷"


def page_ranges(pages):
    parts = []
    for _, run in groupby(enumerate(pages), lambda pair: pair[1] - pair[0]):
        values = [p for _, p in run]
        text = f"P{values[0]:03}"
        if len(values) > 1:
            text += f"-{values[-1]:03}"
        parts.append(text)
    return "、".join(parts)


def alias(title):
    # Keep legacy generated rows intact. A manually entered name can itself
    # look like a legacy title, so distinguish it with a storage marker.
    if not title or re.fullmatch(r"场景 \d+ · .*", title):
        return ""
    return title.removeprefix("custom:")


def scene_list(db, *, include_deleted=False):
    sources = {}
    overrides = {bid:(volume,chapter) for bid,volume,chapter in db.execute("""
        SELECT id,json_extract(body,'$.volume'),json_extract(body,'$.chapter') FROM book_info
        WHERE body IS NOT NULL""")}
    for scene, book, title, page in db.execute("""
        SELECT DISTINCT s.scene,b.id,b.title,json_extract(s.content,'$.page')
        FROM shot s LEFT JOIN book b ON b.id=json_extract(s.content,'$.book')
        WHERE NOT EXISTS (SELECT 1 FROM recycle WHERE scene=s.scene AND sid=s.id)
        ORDER BY s.scene, b.title, b.id, 4
    """):
        if not isinstance(page, int) or page <= 0:
            continue
        # The built-in sample is the only source predating the book table.
        title = title or LABELS.get(scene, ("原页", ""))[0]
        volume, chapter = overrides.get(book, ("",""))
        label = volume_label("卷"+volume) if volume and volume.isdigit() else volume or volume_label(title)
        if chapter:
            label += "_" + (f"第{chapter}话" if chapter.isdigit() else chapter)
        group = sources.setdefault(scene, {}).setdefault(book, {
            "title": title, "label": label, "pages": []
        })
        group["pages"].append(page)

    result = []
    serial = 0
    for sid, revision, stored, deleted in db.execute("""
        SELECT s.id,s.revision,t.title,r.scene FROM scene s
        LEFT JOIN recycle r ON r.scene=s.id AND r.sid=''
        LEFT JOIN scene_title t ON t.id=s.id ORDER BY s.rowid
    """):
        if sid in LABELS:
            default = LABELS[sid][1]
        else:
            serial += 1
            default = f"场景{serial:02}"
        if deleted and not include_deleted:
            continue
        refs = list(sources.get(sid, {}).values())
        prefix = " / ".join(f"{r['label']}_{page_ranges(r['pages'])}" for r in refs)
        name = alias(stored)
        title = "_".join(filter(None, (prefix, name or default)))
        result.append(dict(id=sid, revision=revision, title=title, prefix=prefix,
                           name=name, defaultName=default, sources=refs))
    return result


def rename(store, sid, body):
    with store.transaction(True) as db:
        store.current(db, sid)
        row = db.execute("SELECT title FROM scene_title WHERE id=?", (sid,)).fetchone()
        if alias(row[0] if row else None) != body.expectedName:
            raise HTTPException(409, "另一窗口已更改场景名，请取消并重新加载后再试")
        stored = "custom:" + body.name if body.name else ""
        db.execute("""INSERT INTO scene_title(id,title) VALUES (?,?)
                      ON CONFLICT(id) DO UPDATE SET title=excluded.title""", (sid, stored))
        return next(s for s in scene_list(db) if s["id"] == sid)
