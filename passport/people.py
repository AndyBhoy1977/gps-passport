"""Player details for profiles: position, squad number and a picture.

The pictures are drawn placeholders (a plain silhouette on a coloured disc), never real
people. Upload a real photo per player in the app if you want one: it stays in the
browser session and isn't saved anywhere.
"""
from __future__ import annotations

import hashlib
import io

import pandas as pd
from PIL import Image, ImageDraw

# made-up details for the made-up sample players
SAMPLE = {
    "Player A": {"position": "Winger", "number": 7},
    "Player B": {"position": "Central midfielder", "number": 8},
    "Player C": {"position": "Full-back", "number": 2},
}
DISC = ["#2B3A55", "#3B2F4A", "#24443C", "#4A3326", "#2F3F4F", "#40372A", "#263B48"]


def avatar_png(name: str, size: int = 240) -> bytes:
    """A placeholder picture: silhouette on a disc, colour picked from the name, gold ring."""
    s = size * 4  # draw large, then shrink, for smooth edges
    colour = DISC[int(hashlib.md5(name.encode()).hexdigest(), 16) % len(DISC)]
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, s - 1, s - 1), fill="#C9A24A")
    ring = int(s * 0.035)
    d.ellipse((ring, ring, s - 1 - ring, s - 1 - ring), fill=colour)
    body = (255, 255, 255, 70)
    mask = Image.new("L", (s, s), 0)
    ImageDraw.Draw(mask).ellipse((ring, ring, s - 1 - ring, s - 1 - ring), fill=255)
    fig = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    f = ImageDraw.Draw(fig)
    f.ellipse((s * 0.34, s * 0.18, s * 0.66, s * 0.50), fill=body)              # head
    f.ellipse((s * 0.16, s * 0.56, s * 0.84, s * 1.20), fill=body)              # shoulders
    img.paste(fig, (0, 0), Image.composite(fig, Image.new("RGBA", (s, s)), mask))
    img = img.resize((size, size), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def default_roster(players) -> pd.DataFrame:
    rows = [{"player": p, "position": SAMPLE.get(p, {}).get("position", ""),
             "number": SAMPLE.get(p, {}).get("number")} for p in players]
    return pd.DataFrame(rows)


def roster(ss, players) -> pd.DataFrame:
    """Player details kept in session state, with new players added as they appear."""
    r = ss.get("roster")
    if r is None:
        r = default_roster(players)
    else:
        missing = [p for p in players if p not in set(r["player"])]
        if missing:
            r = pd.concat([r, default_roster(missing)], ignore_index=True)
        r = r[r["player"].isin(players)].reset_index(drop=True)
    ss["roster"] = r
    return r


def photo(ss, player: str) -> bytes:
    """The uploaded photo if there is one, otherwise the placeholder."""
    return (ss.get("photos") or {}).get(player) or avatar_png(player)


def details(ss, player: str) -> dict:
    r = ss.get("roster")
    if r is None or player not in set(r["player"]):
        return {"position": SAMPLE.get(player, {}).get("position", ""), "number": SAMPLE.get(player, {}).get("number")}
    row = r[r["player"] == player].iloc[0]
    num = row["number"]
    return {"position": row["position"] or "", "number": None if pd.isna(num) else int(num)}
