#!/usr/bin/env python3
"""web.py -- small web page on the Pi for browsing the paintings and rating
art styles LIKED / UNKNOWN / DISLIKED.

Ratings are written to styles.json (see styles.py), which paint.py reads on
its next run. Paintings are read straight from archive/ (written by paint.py);
thumbnails are made on demand and cached in archive/thumbs/.

Run:  .venv/bin/python web.py          (serves on 0.0.0.0:8080)
Meant for the home network only -- there is no login. In production it runs
as the systemd service in paint-web.service.
"""

import datetime
import json
import re
import threading
from pathlib import Path

from flask import Flask, abort, redirect, request, send_file, url_for
from jinja2 import DictLoader
from PIL import Image

from styles import DISLIKED, LIKED, RATINGS, UNKNOWN, load_ratings, set_rating

BASE_DIR   = Path(__file__).resolve().parent
ARCHIVE    = BASE_DIR / "archive"
THUMBS     = ARCHIVE / "thumbs"
THUMB_W    = 640
PORT       = 8080
STAMP_RE   = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}-\d{2}-\d{2}$")

app = Flask(__name__)
_thumb_lock = threading.Lock()   # one 4K decode at a time -- it's a Pi 2


# ----------------------------------------------------------------------
# Archive helpers
# ----------------------------------------------------------------------
def nice_date(stamp: str) -> str:
    try:
        d = datetime.datetime.strptime(stamp, "%Y-%m-%dT%H-%M-%S")
        return f"{d.day} {d:%b %Y}"
    except ValueError:
        return stamp


def load_paintings() -> list[dict]:
    """Archived paintings, newest first. Skips sidecars whose JPEG is gone."""
    out = []
    for js in sorted(ARCHIVE.glob("*.json"), reverse=True):
        stamp = js.stem
        if not (ARCHIVE / f"{stamp}.jpg").exists():
            continue
        try:
            data = json.loads(js.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        scene = data.get("scene", {})
        out.append({
            "stamp": stamp,
            "date": nice_date(stamp),
            "style": scene.get("art_style", ""),
            "theme": scene.get("theme", ""),
            "scene": scene,
        })
    return out


def clean_stale_thumbs() -> None:
    """Drop thumbnails whose painting was pruned from the archive."""
    if not THUMBS.exists():
        return
    for t in THUMBS.glob("*.jpg"):
        if not (ARCHIVE / t.name).exists():
            t.unlink(missing_ok=True)


def check_stamp(stamp: str) -> Path:
    if not STAMP_RE.match(stamp):
        abort(404)
    path = ARCHIVE / f"{stamp}.jpg"
    if not path.exists():
        abort(404)
    return path


def safe_next(default: str) -> str:
    """Only redirect back to our own pages."""
    nxt = request.form.get("next", "")
    return nxt if nxt.startswith("/") and not nxt.startswith("//") else default


# ----------------------------------------------------------------------
# Templates
# ----------------------------------------------------------------------
TEMPLATES = {
    "base.html": """<!doctype html>
<html lang="en"><head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{% block title %}Paintings{% endblock %}</title>
<style>
  :root { --bg:#121212; --card:#1e1e1e; --text:#e8e6e3; --muted:#9a968f;
          --liked:#3f9d5b; --unknown:#6b6b6b; --disliked:#b84a4a; --line:#2c2c2c; }
  * { box-sizing:border-box; }
  body { margin:0; background:var(--bg); color:var(--text);
         font:15px/1.45 -apple-system, system-ui, "Segoe UI", sans-serif; }
  a { color:inherit; }
  header { display:flex; gap:20px; align-items:baseline; padding:14px 16px;
           border-bottom:1px solid var(--line); position:sticky; top:0;
           background:var(--bg); z-index:1; }
  header h1 { font-size:17px; margin:0; font-weight:600; }
  header nav a { color:var(--muted); text-decoration:none; margin-right:14px; }
  header nav a.on { color:var(--text); }
  main { padding:16px; max-width:1400px; margin:0 auto; }
  .grid { display:grid; gap:16px; grid-template-columns:repeat(auto-fill, minmax(280px, 1fr)); }
  .card { background:var(--card); border-radius:8px; overflow:hidden; }
  .card img { display:block; width:100%; aspect-ratio:16/9; object-fit:cover; background:#000; }
  .card .body { padding:10px 12px 12px; }
  .meta { color:var(--muted); font-size:13px; }
  .style { font-weight:600; margin:2px 0 8px; }
  .badge { display:inline-block; font-size:11px; text-transform:uppercase; letter-spacing:.04em;
           padding:1px 7px; border-radius:9px; color:#fff; vertical-align:2px; }
  .b-liked { background:var(--liked); } .b-unknown { background:var(--unknown); }
  .b-disliked { background:var(--disliked); }
  form.rate { display:flex; gap:6px; margin:0; }
  form.rate button { flex:1; border:1px solid var(--line); background:#262626; color:var(--text);
           padding:6px 4px; border-radius:6px; font:inherit; font-size:13px; cursor:pointer; }
  form.rate button.on.liked { background:var(--liked); border-color:var(--liked); }
  form.rate button.on.unknown { background:var(--unknown); border-color:var(--unknown); }
  form.rate button.on.disliked { background:var(--disliked); border-color:var(--disliked); }
  .cols { display:grid; gap:16px; grid-template-columns:repeat(auto-fit, minmax(300px, 1fr)); }
  .col h2 { font-size:15px; margin:0 0 10px; }
  .row { display:flex; gap:10px; align-items:center; background:var(--card);
         border-radius:8px; padding:8px; margin-bottom:8px; }
  .row img { width:72px; aspect-ratio:16/9; object-fit:cover; border-radius:4px; flex:none; }
  .row .ph { width:72px; aspect-ratio:16/9; border-radius:4px; background:#2a2a2a; flex:none; }
  .row .name { flex:1; min-width:0; }
  .row form.rate { flex:none; }
  .row form.rate button { flex:none; padding:4px 8px; }
  .add { display:flex; gap:8px; margin:0 0 20px; flex-wrap:wrap; }
  .add input { flex:1; min-width:200px; padding:8px; border-radius:6px; border:1px solid var(--line);
               background:#1a1a1a; color:var(--text); font:inherit; }
  .add button { padding:8px 14px; border-radius:6px; border:0; background:var(--liked);
                color:#fff; font:inherit; cursor:pointer; }
  .full img { width:100%; height:auto; border-radius:8px; display:block; }
  dl { display:grid; grid-template-columns:max-content 1fr; gap:6px 16px; margin:16px 0; }
  dt { color:var(--muted); } dd { margin:0; }
  .summary { color:var(--muted); margin:0 0 16px; }
</style></head>
<body>
<header><h1>Paintings</h1>
<nav><a href="{{ url_for('gallery') }}" class="{{ 'on' if page=='gallery' }}">Gallery</a>
<a href="{{ url_for('styles_page') }}" class="{{ 'on' if page=='styles' }}">Styles</a></nav></header>
<main>{% block main %}{% endblock %}</main>
</body></html>""",

    "rate.html": """{% macro rate(style, current, next) -%}
<form class="rate" method="post" action="{{ url_for('rate') }}">
  <input type="hidden" name="style" value="{{ style }}">
  <input type="hidden" name="next" value="{{ next }}">
  {% for r, label in [('liked','Like'),('unknown','Unknown'),('disliked','Dislike')] %}
  <button name="rating" value="{{ r }}" class="{{ r }}{{ ' on' if current==r }}">{{ label }}</button>
  {% endfor %}
</form>
{%- endmacro %}""",

    "gallery.html": """{% extends "base.html" %}{% from "rate.html" import rate %}
{% block main %}
<p class="summary">{{ paintings|length }} paintings ·
 {{ counts.liked }} liked · {{ counts.unknown }} unknown · {{ counts.disliked }} disliked styles</p>
<div class="grid">
{% for p in paintings %}
  {% set r = ratings.get(p.style, 'unknown') %}
  <div class="card">
    <a href="{{ url_for('painting', stamp=p.stamp) }}"><img loading="lazy"
       src="{{ url_for('thumb', stamp=p.stamp) }}" alt="{{ p.style }}"></a>
    <div class="body">
      <div class="meta">{{ p.date }}{% if p.theme %} · {{ p.theme }}{% endif %}</div>
      <div class="style">{{ p.style or '(no style recorded)' }}
        <span class="badge b-{{ r }}">{{ r }}</span></div>
      {% if p.style %}{{ rate(p.style, r, request.path) }}{% endif %}
    </div>
  </div>
{% endfor %}
</div>
{% endblock %}""",

    "painting.html": """{% extends "base.html" %}{% from "rate.html" import rate %}
{% block title %}{{ p.style }} · {{ p.date }}{% endblock %}
{% block main %}
<div class="full"><a href="{{ url_for('image', stamp=p.stamp) }}">
  <img src="{{ url_for('image', stamp=p.stamp) }}" alt="{{ p.style }}"></a></div>
<h2 style="margin:16px 0 8px">{{ p.style }} <span class="badge b-{{ r }}">{{ r }}</span></h2>
{% if p.style %}{{ rate(p.style, r, request.path) }}{% endif %}
<dl>
  <dt>Date</dt><dd>{{ p.date }}</dd>
  {% if p.theme %}<dt>Theme</dt><dd>{{ p.theme }}</dd>{% endif %}
  <dt>Setting</dt><dd>{{ p.scene.environment }}</dd>
  <dt>Pet is</dt><dd>{{ p.scene.activity }}</dd>
  <dt>Mood</dt><dd>{{ p.scene.mood }}</dd>
  <dt>Palette</dt><dd>{{ p.scene.palette }}</dd>
</dl>
{% endblock %}""",

    "styles.html": """{% extends "base.html" %}{% from "rate.html" import rate %}
{% block title %}Styles{% endblock %}
{% block main %}
<form class="add" method="post" action="{{ url_for('add_style') }}">
  <input name="style" placeholder="Add a new style, e.g. Hundertwasser" required>
  <button>Add as unknown</button>
</form>
<p class="summary">Daily pick: liked 2/3 of the time, unknown 1/3, disliked never.</p>
<div class="cols">
{% for r, title in [('liked','Liked'),('unknown','Unknown'),('disliked','Disliked')] %}
  <div class="col"><h2>{{ title }} ({{ groups[r]|length }})</h2>
  {% for s in groups[r] %}
    <div class="row">
      {% if s.latest %}<a href="{{ url_for('painting', stamp=s.latest) }}"><img loading="lazy"
         src="{{ url_for('thumb', stamp=s.latest) }}" alt=""></a>{% else %}<div class="ph"></div>{% endif %}
      <div class="name">{{ s.name }}<div class="meta">{{ s.count }} painting{{ '' if s.count==1 else 's' }}</div></div>
      {{ rate(s.name, r, request.path) }}
    </div>
  {% endfor %}
  </div>
{% endfor %}
</div>
{% endblock %}""",
}
app.jinja_loader = DictLoader(TEMPLATES)


def render(name: str, **ctx):
    return app.jinja_env.get_template(name).render(request=request, **ctx)


# ----------------------------------------------------------------------
# Routes
# ----------------------------------------------------------------------
@app.get("/")
def gallery():
    clean_stale_thumbs()
    ratings = load_ratings()
    counts = {r: sum(1 for v in ratings.values() if v == r) for r in RATINGS}
    return render("gallery.html", page="gallery", paintings=load_paintings(),
                  ratings=ratings, counts=counts)


@app.get("/painting/<stamp>")
def painting(stamp):
    check_stamp(stamp)
    p = next((p for p in load_paintings() if p["stamp"] == stamp), None)
    if p is None:
        abort(404)
    r = load_ratings().get(p["style"], UNKNOWN)
    return render("painting.html", page="gallery", p=p, r=r)


@app.get("/styles")
def styles_page():
    ratings = load_ratings()
    for p in load_paintings():          # styles used in paintings but not rated yet
        if p["style"] and p["style"] not in ratings:
            ratings[p["style"]] = UNKNOWN
    stats: dict[str, dict] = {}
    for p in load_paintings():          # newest first, so the first hit is the latest
        st = stats.setdefault(p["style"], {"count": 0, "latest": p["stamp"]})
        st["count"] += 1
    groups = {r: [] for r in RATINGS}
    for name, r in sorted(ratings.items(), key=lambda kv: kv[0].lower()):
        st = stats.get(name, {"count": 0, "latest": None})
        groups[r].append({"name": name, **st})
    # within each group, styles with paintings first (most used first)
    for r in groups:
        groups[r].sort(key=lambda s: (-s["count"], s["name"].lower()))
    return render("styles.html", page="styles", groups=groups)


@app.post("/rate")
def rate():
    style, rating = request.form.get("style", ""), request.form.get("rating", "")
    if rating not in RATINGS or not style.strip():
        abort(400)
    set_rating(style, rating)
    return redirect(safe_next(url_for("gallery")), code=303)


@app.post("/styles/add")
def add_style():
    style = request.form.get("style", "").strip()
    if not style:
        abort(400)
    if style not in load_ratings():     # never overwrite an existing rating
        set_rating(style, UNKNOWN)
    return redirect(url_for("styles_page"), code=303)


@app.get("/image/<stamp>.jpg")
def image(stamp):
    return send_file(check_stamp(stamp), mimetype="image/jpeg", max_age=86400)


@app.get("/thumb/<stamp>.jpg")
def thumb(stamp):
    src = check_stamp(stamp)
    dst = THUMBS / f"{stamp}.jpg"
    if not dst.exists():
        with _thumb_lock:
            if not dst.exists():
                THUMBS.mkdir(exist_ok=True)
                with Image.open(src) as im:
                    im.draft("RGB", (THUMB_W * 2, THUMB_W * 2))   # fast JPEG downscale
                    im = im.convert("RGB")
                    im.thumbnail((THUMB_W, THUMB_W))
                    tmp = dst.with_suffix(".tmp")
                    im.save(tmp, "JPEG", quality=82)
                    tmp.replace(dst)
    return send_file(dst, mimetype="image/jpeg", max_age=86400)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=PORT, threaded=True)
