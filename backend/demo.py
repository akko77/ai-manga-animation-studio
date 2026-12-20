"""Optional sample and compatibility labels for the pre-project workspace."""
import json

SCENE = "noise"
LABELS = {SCENE: ("第09卷", "Noise · 身份揭晓")}


def sample():
    cards = []
    for n in range(1, 12):
        cards.append(dict(id=f"S{n:02}", source=f"S{4 if n == 5 else n:02}.jpg",
                          page=34 if n < 7 else 35 if n < 11 else 36,
                          region={4:"上方分格", 5:"下方分格"}.get(n, "全图")))
    return cards


def seed(db, cards=None):
    from .store import Group
    entries = cards if cards is not None else sample()
    groups = [] if cards is not None else [Group(id=k).model_dump() for k in "ABC"]
    rows = [dict(id=c["id"], groupId="AAABBBCCCCC"[i] if groups else None)
            for i,c in enumerate(entries)]
    db.execute("INSERT INTO scene VALUES (?,0,?)",
               (SCENE,json.dumps(dict(shots=rows,groups=groups))))
    for card in entries:
        y = {"上方分格":0, "下方分格":100}.get(card.get("region"),50)
        db.execute("INSERT INTO shot VALUES (?, ?, ?, ?, 0)",
                   (card["id"],SCENE,json.dumps(card),json.dumps(dict(mode="cover",x=50,y=y))))
