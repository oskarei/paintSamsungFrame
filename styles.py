"""styles.py -- art-style ratings shared by paint.py and web.py.

Each art style is rated LIKED, DISLIKED or UNKNOWN. The ratings live in
styles.json on the Pi (gitignored, owned by the web UI -- never deploy it
from a laptop). artStyles in git is only the catalogue: styles listed there
but missing from styles.json are added as UNKNOWN on every load, so adding a
style to artStyles still works.

Picking: LIKED 2/3 of the time, UNKNOWN 1/3, DISLIKED never. If one of the
two pools is empty the other is used.

This is the one shared module in the project: web.py can't import paint.py
(that sets up the Gemini client and logging at import time).
"""

import json
import os
import random
from pathlib import Path

BASE_DIR        = Path(__file__).resolve().parent
ART_STYLES_FILE = BASE_DIR / "artStyles"     # catalogue, one style per line
RATINGS_FILE    = BASE_DIR / "styles.json"   # {style: liked|disliked|unknown}

LIKED, DISLIKED, UNKNOWN = "liked", "disliked", "unknown"
RATINGS     = (LIKED, UNKNOWN, DISLIKED)
LIKED_SHARE = 2 / 3                          # chance of drawing from LIKED


def load_catalogue() -> list[str]:
    """Read artStyles. One style per line; blank lines and lines starting
    with '#' are ignored so the file can stay annotated."""
    if not ART_STYLES_FILE.exists():
        raise FileNotFoundError(f"Art styles file not found: {ART_STYLES_FILE}")
    styles = []
    for line in ART_STYLES_FILE.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            styles.append(line)
    return styles


def load_ratings() -> dict[str, str]:
    """Return {style: rating}. Seeds styles.json from artStyles on first run
    and adds any catalogue style that's missing as UNKNOWN."""
    ratings: dict[str, str] = {}
    if RATINGS_FILE.exists():
        ratings = json.loads(RATINGS_FILE.read_text(encoding="utf-8"))
    changed = not RATINGS_FILE.exists()
    for style in load_catalogue():
        if style not in ratings:
            ratings[style] = UNKNOWN
            changed = True
    if changed:
        save_ratings(ratings)
    return ratings


def save_ratings(ratings: dict[str, str]) -> None:
    """Write styles.json atomically, so paint.py never reads half a file."""
    tmp = RATINGS_FILE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(dict(sorted(ratings.items(), key=lambda kv: kv[0].lower())),
                              indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, RATINGS_FILE)


def set_rating(style: str, rating: str) -> None:
    """Set one style's rating (adding the style if it's new)."""
    if rating not in RATINGS:
        raise ValueError(f"Unknown rating: {rating!r}")
    style = style.strip()
    if not style:
        raise ValueError("Style name is empty")
    ratings = load_ratings()
    ratings[style] = rating
    save_ratings(ratings)


def pick_style(ratings: dict[str, str]) -> tuple[str, str]:
    """Pick today's style: LIKED with chance LIKED_SHARE, else UNKNOWN.
    Returns (style, pool). DISLIKED styles are never picked."""
    liked   = [s for s, r in ratings.items() if r == LIKED]
    unknown = [s for s, r in ratings.items() if r == UNKNOWN]
    if not liked and not unknown:
        raise ValueError("No usable art styles: every style is disliked.")
    if liked and (not unknown or random.random() < LIKED_SHARE):
        return random.choice(liked), LIKED
    return random.choice(unknown), UNKNOWN
