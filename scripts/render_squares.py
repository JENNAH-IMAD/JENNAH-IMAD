#!/usr/bin/env python3
"""Render the profile README as animated SVG cards made of contribution squares.

Every card is drawn twice, light and dark, into cards/ and README.md switches
between them with <picture> and prefers-color-scheme. GitHub shows the cards as
images, so they only use what an <img> allows: inline CSS keyframes, SMIL and no
outside files. Each card loops: build, hold, clear, build again.

Inputs:
  profile.json             the details shown on the cards (the only file to edit)
  data/contributions.json  contribution calendar (scripts/fetch_github.py)
  data/github.json         stats and languages (scripts/fetch_github.py); when it
                           is missing the cards show sample data with a label
  data/portrait.b64        the photo redrawn as squares
  data/icons.json          logos from simple-icons (CC0)

Set STATIC=1 to render every card in its finished state (for previews).
"""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import io
import json
import math
import os
import random
import re
from html import escape
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "cards"
DATA = ROOT / "data"
CONFIG = json.loads((ROOT / "profile.json").read_text(encoding="utf-8"))
ICONS = json.loads((DATA / "icons.json").read_text(encoding="utf-8"))["icons"]
STATIC = bool(os.environ.get("STATIC"))
FONT = "'JetBrains Mono',ui-monospace,SFMono-Regular,Menlo,Consolas,'Liberation Mono',monospace"
FULL, HALF = 1280, 630

# ---- colours ----------------------------------------------------------------------
# squares: empty -> full. face: 6 shades from "background-like" to "strongest" for the portrait.
PALETTES = {
    "red": {
        "light": dict(bg="#FBF3EC", border="#EAD3CC", text="#1E0B0C", muted="#7A5E5A", panel="#F3E3DD",
                      accent="#E1141A", other="#6B5450",
                      sq=["#F1E2DD", "#F7C6BF", "#F08A80", "#E1141A", "#9A0B10"],
                      face=["#F7C6BF", "#F08A80", "#E8504A", "#E1141A", "#B80E14", "#9A0B10"]),
        "dark": dict(bg="#140A0B", border="#2E1A1C", text="#FBF3EC", muted="#A98F8B", panel="#211213",
                     accent="#E1141A", other="#A98F8B",
                     sq=["#24100F", "#5A0D12", "#9A1218", "#E1141A", "#FF5A5E"],
                     face=["#5A0D12", "#7A1015", "#9A1218", "#E1141A", "#FF5A5E", "#FF9A9C"]),
    },
    "blue": {
        "light": dict(bg="#F4F7FB", border="#D3DDEA", text="#0B1220", muted="#5A6578", panel="#E6EDF6",
                      accent="#1A5CE1", other="#56607A",
                      sq=["#E1E8F1", "#BFD3F7", "#80A8F0", "#1A5CE1", "#0B2F9A"],
                      face=["#BFD3F7", "#80A8F0", "#4A82E8", "#1A5CE1", "#0E40B8", "#0B2F9A"]),
        "dark": dict(bg="#0A0E14", border="#1A2230", text="#EEF3FB", muted="#8B98A9", panel="#121A26",
                     accent="#1A5CE1", other="#8B98A9",
                     sq=["#0F1724", "#0D2A5A", "#12409A", "#1A5CE1", "#5A9BFF"],
                     face=["#0D2A5A", "#102F70", "#12409A", "#1A5CE1", "#5A9BFF", "#9AC2FF"]),
    },
}
PAL = PALETTES.get(CONFIG.get("accent", "red"), PALETTES["red"])
THEMES = ("light", "dark")

# ---- animation --------------------------------------------------------------------
CYCLE = 12  # seconds: build, hold, clear, build again
CSS = f"""
@keyframes pop{{0%{{opacity:0;transform:scale(.2)}}3%{{opacity:1;transform:scale(1.15)}}5%,86%{{opacity:1;transform:none}}92%,100%{{opacity:0;transform:scale(.5)}}}}
@keyframes fadec{{0%{{opacity:0}}4%,86%{{opacity:1}}92%,100%{{opacity:0}}}}
@keyframes drop{{0%{{opacity:0;transform:translateY(-60px)}}4%{{opacity:1;transform:translateY(3px)}}6%,86%{{opacity:1;transform:none}}92%,100%{{opacity:0;transform:none}}}}
@keyframes flip{{0%{{opacity:0;transform:scaleX(0)}}4%{{opacity:1;transform:scaleX(1.06)}}6%,86%{{opacity:1;transform:none}}92%,100%{{opacity:0;transform:scaleX(0)}}}}
@keyframes slide{{0%{{opacity:0;transform:translateX(-24px)}}5%,86%{{opacity:1;transform:none}}92%,100%{{opacity:0;transform:none}}}}
@keyframes branch{{0%{{transform:scaleY(0)}}20%,86%{{transform:scaleY(1)}}92%,100%{{transform:scaleY(0)}}}}
@keyframes codeTurn{{0%,65%{{transform:rotate(0deg)}}100%{{transform:rotate(360deg)}}}}
@keyframes sheen{{0%{{transform:translateX(-300px) skewX(-20deg)}}30%,100%{{transform:translateX(900px) skewX(-20deg)}}}}
@keyframes ring{{0%{{opacity:.7;transform:scale(.4)}}100%{{opacity:0;transform:scale(1.6)}}}}
@keyframes tilein{{0%{{opacity:0;transform:translateY(90px) scale(.6) rotate(-9deg)}}55%{{opacity:1;transform:translateY(-10px) scale(1.05) rotate(2deg)}}75%{{transform:translateY(3px) scale(.98) rotate(-.8deg)}}90%{{transform:translateY(-1px) scale(1.01) rotate(.2deg)}}100%{{opacity:1;transform:none}}}}
@keyframes arrowin{{0%{{opacity:0;transform:translateX(-30px)}}60%{{opacity:1;transform:translateX(6px)}}100%{{opacity:1;transform:none}}}}
@keyframes nudge{{0%,100%{{transform:none}}50%{{transform:translate(3px,-3px)}}}}
@keyframes roll{{from{{transform:translateY(60px)}}to{{transform:none}}}}
@keyframes blink{{0%,100%{{opacity:1}}50%{{opacity:.2}}}}
.q{{opacity:0;transform-box:fill-box;transform-origin:center;animation:pop {CYCLE}s cubic-bezier(.2,.8,.2,1) infinite both}}
.o{{opacity:0;animation:fadec {CYCLE}s ease-out infinite both}}
.dr{{opacity:0;transform-box:fill-box;animation:drop {CYCLE}s cubic-bezier(.2,.8,.2,1) infinite both}}
.fl{{opacity:0;transform-box:fill-box;transform-origin:center;animation:flip {CYCLE}s cubic-bezier(.2,.8,.2,1) infinite both}}
.sl{{opacity:0;transform-box:fill-box;animation:slide {CYCLE}s cubic-bezier(.2,.7,.2,1) infinite both}}
.br{{transform-box:fill-box;transform-origin:top;animation:branch {CYCLE}s ease-out infinite both}}
.code-turn{{transform-box:fill-box;transform-origin:center;animation:codeTurn 8s cubic-bezier(.45,0,.25,1) infinite}}
.sh{{animation:sheen 6s ease-in-out infinite}}
.rg{{opacity:0;transform-box:fill-box;transform-origin:center;animation:ring 3s ease-out infinite}}
.ti{{opacity:0;transform-box:fill-box;transform-origin:50% 60%;animation:tilein 1.1s cubic-bezier(.2,.8,.2,1) both}}
.ai{{opacity:0;transform-box:fill-box;animation:arrowin .7s cubic-bezier(.2,.7,.2,1) both}}
.n{{transform-box:fill-box;animation:nudge 1.8s ease-in-out infinite}}
.ro{{transform-box:fill-box;animation:roll .8s cubic-bezier(.15,.8,.2,1) both}}
.live{{animation:blink 1.6s ease-in-out infinite}}
@media (prefers-reduced-motion: reduce){{.q,.o,.dr,.fl,.sl,.br,.code-turn,.ti,.ai,.n,.ro,.live{{animation:none!important;opacity:1!important;transform:none!important}}.sh,.rg,.cu{{display:none}}.cf{{opacity:1!important}}}}
"""
STATIC_CSS = ".q,.o,.dr,.fl,.sl,.br,.code-turn,.ti,.ai,.n,.ro,.live{animation:none!important;opacity:1!important;transform:none!important}.sh,.rg,.cu{display:none}.cf{opacity:1!important}"


def d(seconds: float) -> str:
    return f'style="animation-delay:{seconds:.2f}s"'


def svg(w: int, h: int, body: str, label: str, t: dict) -> str:
    css = CSS + (STATIC_CSS if STATIC else "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" role="img" '
            f'aria-label="{escape(label)}"><title>{escape(label)}</title><style>{css}</style>'
            f'<rect x=".5" y=".5" width="{w-1}" height="{h-1}" rx="14" fill="{t["bg"]}" stroke="{t["border"]}"/>'
            f'<g font-family="{FONT}">{body}</g></svg>')


def write(name: str, w: int, h: int, label: str, draw) -> None:
    OUT.mkdir(exist_ok=True)
    for theme in THEMES:
        t = PAL[theme]
        content = svg(w, h, draw(t, theme), label, t)
        (OUT / f"{name}-{theme}.svg").write_text(content, encoding="utf-8")
    print(f"wrote cards/{name}-{{light,dark}}.svg ({len(content) // 1024} KB)")


def text(x, y, s, t, size=14, color=None, weight=400, anchor="start", extra=""):
    return (f'<text x="{x}" y="{y}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}" '
            f'fill="{color or t["text"]}" {extra}>{escape(str(s))}</text>')


def title(x, y, s, t, size=22):
    return text(x, y, s, t, size, weight=700)


def sample_label(w, h, t):
    return text(w - 24, h - 16, "Sample data", t, 10, t["muted"], anchor="end")


def sq(x, y, size, fill, cls="q", delay=0.0, r=None):
    r = size * 0.22 if r is None else r
    attr = f' class="{cls}" {d(delay)}' if cls else ""
    return f'<rect{attr} x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" rx="{r:.1f}" fill="{fill}"/>'


def icon(name: str, x: float, y: float, size: float, color: str) -> str:
    """Logo from simple-icons (24x24 viewBox), or a simple line icon."""
    s = size / 24
    if name in ICONS:
        return f'<path transform="translate({x:.1f} {y:.1f}) scale({s:.3f})" d="{ICONS[name]}" fill="{color}"/>'
    lines = {
        "code": "M8 6 2 12l6 6M16 6l6 6-6 6",
        "globe": "M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20M2 12h20M12 2c3 3 4 6.5 4 10s-1 7-4 10c-3-3-4-6.5-4-10s1-7 4-10",
        "mail": "M3 5h18v14H3zM3 6l9 7 9-7",
        "linkedin": "M4 3h16a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1M7.5 10v7M7.5 7v.01M11.5 17v-7M11.5 13a3 3 0 0 1 6 0v4",
    }[name]
    return (f'<path transform="translate({x:.1f} {y:.1f}) scale({s:.3f})" d="{lines}" fill="none" stroke="{color}" '
            f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>')


# ---- data -------------------------------------------------------------------------
def load_stats() -> tuple[dict, bool]:
    path = DATA / "github.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8")), False
    return ({"commits": 120, "prs": 14, "issues": 6, "stars": 5, "repos": 14, "followers": 0,
             "languages": {"TypeScript": 35, "Java": 25, "C#": 18, "Python": 14, "Other": 8}}, True)


def load_days() -> list[dict]:
    return json.loads((DATA / "contributions.json").read_text(encoding="utf-8"))["days"]


def streaks(days: list[dict]) -> dict:
    best, run, start = (0, None, None), 0, None
    for day in days:
        if day["count"]:
            run += 1
            start = start or day["date"]
            if run > best[0]:
                best = (run, start, day["date"])
        else:
            run, start = 0, None
    i = len(days) - 1
    if days[i]["date"] == dt.date.today().isoformat() and not days[i]["count"]:
        i -= 1
    end = days[i]["date"] if i >= 0 else None
    cur = 0
    while i >= 0 and days[i]["count"]:
        cur += 1
        i -= 1
    cur_start = days[i + 1]["date"] if cur else None
    return {"total": sum(x["count"] for x in days), "current": cur, "current_range": (cur_start, end if cur else None),
            "longest": best[0], "longest_range": (best[1], best[2])}


def level(count: int, top: int) -> int:
    if count <= 0:
        return 0
    return min(4, 1 + int(3 * count / max(1, top)))


# ---- 1 · header -------------------------------------------------------------------
FONT5x7 = {
    "A": ["01110", "10001", "10001", "11111", "10001", "10001", "10001"],
    "D": ["11110", "10001", "10001", "10001", "10001", "10001", "11110"],
    "E": ["11111", "10000", "10000", "11110", "10000", "10000", "11111"],
    "H": ["10001", "10001", "10001", "11111", "10001", "10001", "10001"],
    "I": ["11111", "00100", "00100", "00100", "00100", "00100", "11111"],
    "J": ["00111", "00010", "00010", "00010", "00010", "10010", "01100"],
    "M": ["10001", "11011", "10101", "10101", "10001", "10001", "10001"],
    "N": ["10001", "11001", "10101", "10011", "10001", "10001", "10001"],
    "B": ["11110", "10001", "10001", "11110", "10001", "10001", "11110"],
    "C": ["01110", "10001", "10000", "10000", "10000", "10001", "01110"],
    "F": ["11111", "10000", "10000", "11110", "10000", "10000", "10000"],
    "G": ["01110", "10001", "10000", "10111", "10001", "10001", "01111"],
    "K": ["10001", "10010", "10100", "11000", "10100", "10010", "10001"],
    "L": ["10000", "10000", "10000", "10000", "10000", "10000", "11111"],
    "O": ["01110", "10001", "10001", "10001", "10001", "10001", "01110"],
    "P": ["11110", "10001", "10001", "11110", "10000", "10000", "10000"],
    "R": ["11110", "10001", "10001", "11110", "10100", "10010", "10001"],
    "S": ["01111", "10000", "10000", "01110", "00001", "00001", "11110"],
    "T": ["11111", "00100", "00100", "00100", "00100", "00100", "00100"],
    "U": ["10001", "10001", "10001", "10001", "10001", "10001", "01110"],
    "V": ["10001", "10001", "10001", "10001", "10001", "01010", "00100"],
    "W": ["10001", "10001", "10001", "10101", "10101", "11011", "10001"],
    "X": ["10001", "10001", "01010", "00100", "01010", "10001", "10001"],
    "Y": ["10001", "10001", "01010", "00100", "00100", "00100", "00100"],
    "Z": ["11111", "00001", "00010", "00100", "01000", "10000", "11111"],
    " ": ["00000"] * 7,
}

# head and neck outline on the 40x40 grid (column, row), used to drop the curtain behind
HEAD = [(14, 1), (22, 0), (29, 2), (32, 7), (32, 14), (31, 20), (29, 26), (25, 31), (25, 34), (30, 37), (36, 40),
        (5, 40), (11, 37), (14, 33), (13, 28), (9, 23), (8, 17), (10, 15), (10, 8)]


def inside(px: float, py: float, poly) -> bool:
    hit = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > py) != (y2 > py) and px < x1 + (py - y1) * (x2 - x1) / (y2 - y1):
            hit = not hit
    return hit


def portrait_levels(n: int = 40) -> list[list[int]]:
    """0 = empty background, 1..6 = brightness of the face from dark to light."""
    raw = base64.b64decode((DATA / "portrait.b64").read_text())
    img = ImageOps.grayscale(Image.open(io.BytesIO(raw)))
    w, h = img.size
    side = int(w * 0.62)
    left, top = int(w * 0.18), int(h * 0.07)
    crop = img.crop((left, top, left + side, top + side)).resize((n, n), Image.LANCZOS)
    px = crop.load()
    face = sorted(px[c, r] for r in range(n) for c in range(n) if inside(c + .5, r + .5, HEAD))
    lo, hi = face[len(face) * 4 // 100], face[len(face) * 97 // 100]
    grid = []
    for row in range(n):
        line = []
        for col in range(n):
            if not inside(col + .5, row + .5, HEAD):
                line.append(0)
                continue
            v = min(1, max(0, (px[col, row] - lo) / max(1, hi - lo)))
            line.append(1 + min(5, int(v * 6)))
        grid.append(line)
    return grid


def header() -> None:
    w, h = FULL, 420
    grid = portrait_levels()
    lines = [s.upper() for s in CONFIG["name_lines"]]
    cols = max(len(s) for s in lines) * 6 + 1
    rows = len(lines) * 8 + 1
    rng = random.Random(CONFIG["username"])
    noise = [[rng.choice([0, 0, 0, 0, 1, 1]) for _ in range(cols)] for _ in range(rows)]
    lit = set()
    for li, word in enumerate(lines):
        for ci, ch in enumerate(word):
            for r, bits in enumerate(FONT5x7.get(ch, FONT5x7[" "])):
                for c, b in enumerate(bits):
                    if b == "1":
                        lit.add((1 + li * 8 + r, 1 + ci * 6 + c))
    step_n = min(640 / cols, 280 / rows)
    cell_n = step_n * 0.82
    nx, ny = 380, 36

    def draw(t, theme):
        out = []
        # portrait: 40x40, built diagonally
        step, cell, px0, py0 = 8.6, 7.4, 36, 36
        out.append(f'<defs><pattern id="pg" x="{px0}" y="{py0}" width="{step}" height="{step}" patternUnits="userSpaceOnUse">'
                   f'<rect width="{cell}" height="{cell}" rx="1.6" fill="{t["sq"][0]}"/></pattern></defs>'
                   f'<rect x="{px0}" y="{py0}" width="{40*step}" height="{40*step}" fill="url(#pg)"/><g>')
        groups: dict[int, list[str]] = {}
        for row in range(40):
            for col in range(40):
                v = grid[row][col]
                if not v:
                    continue
                shade = t["face"][v - 1] if theme == "dark" else t["face"][6 - v]
                groups.setdefault((row + col) // 2, []).append(
                    sq(px0 + col * step, py0 + row * step, cell, shade, cls=None, r=1.6))
        for k, cells in sorted(groups.items()):
            out.append(f'<g class="o" {d(0.2 + k * 0.045)}>{"".join(cells)}</g>')
        out.append('</g>')
        # name on a contribution graph
        out.append(f'<defs><clipPath id="nm"><rect x="{nx}" y="{ny}" width="{cols*step_n:.1f}" height="{rows*step_n:.1f}"/></clipPath>'
                   f'<linearGradient id="gl" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                   f'<stop offset=".5" stop-color="#fff" stop-opacity="{.45 if theme == "dark" else .6}"/>'
                   f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient></defs>')
        for r in range(rows):
            for c in range(cols):
                lvl = noise[r][c] if (r, c) not in lit else 1
                out.append(sq(nx + c * step_n, ny + r * step_n, cell_n, t["sq"][lvl], cls=None, r=2))
        for (r, c) in sorted(lit, key=lambda rc: rc[1]):
            fill = t["sq"][4] if (r + c) % 4 else t["sq"][3]
            out.append(sq(nx + c * step_n, ny + r * step_n, cell_n, fill, delay=1.4 + c * 0.05, r=2))
        out.append(f'<g clip-path="url(#nm)"><rect class="sh" style="animation-delay:3.6s" x="{nx}" y="{ny-20}" '
                   f'width="120" height="{rows*step_n+40:.0f}" fill="url(#gl)" transform="translate(-300 0)"/></g>')
        ty = ny + rows * step_n + 42
        out.append(f'<g class="sl" {d(3.2)}>{text(nx, ty, CONFIG["role"], t, 24, weight=700)}</g>')
        out.append(f'<g class="sl" {d(3.4)}>{text(nx, ty + 32, CONFIG["location"], t, 15, t["muted"])}</g>')
        # spinning </> logo, kept from the previous profile
        cx, cy = 1150, 175
        ring = t["border"]
        out.append(f'<circle class="rg" cx="{cx}" cy="{cy}" r="88" fill="none" stroke="{t["accent"]}" stroke-width="2"/>'
                   f'<circle cx="{cx}" cy="{cy}" r="88" fill="{t["panel"]}" stroke="{ring}" stroke-width="2"/>'
                   f'<g class="code-turn"><g transform="translate({cx-72} {cy-84}) scale(1.6)" stroke="{t["text"]}" stroke-width="7" '
                   f'stroke-linecap="round" stroke-linejoin="round" fill="none"><path d="M27 31 8 52l19 21M64 31l19 21-19 21M56 15 36 89"/></g></g>')
        out.append(f'<rect class="live" x="{cx-6}" y="{cy+118}" width="12" height="12" rx="3" fill="{t["accent"]}"/>')
        return "".join(out)

    write("header", w, h, f'{" ".join(CONFIG["name_lines"])}, {CONFIG["role"]}, {CONFIG["location"]}', draw)


# ---- 2 · about (git log) ------------------------------------------------------------
def about() -> None:
    items = CONFIG["about"]
    w, h = FULL, 96 + len(items) * 44

    def draw(t, theme):
        out = [text(36, 48, "$ git log --graph", t, 15, t["muted"])]
        x0, y0 = 46, 84
        out.append(f'<rect class="br" {d(0.3)} x="{x0-1.5}" y="{y0}" width="3" height="{(len(items)-1)*44}" fill="{t["accent"]}"/>')
        for i, item in enumerate(items):
            y = y0 + i * 44
            sha = hashlib.sha1(item["message"].encode()).hexdigest()[:7]
            head = " (HEAD -> main)" if i == 0 else ""
            out.append(sq(x0 - 8, y - 8, 16, t["accent"], delay=0.3 + i * 0.35, r=3))
            out.append(f'<g class="sl" {d(0.4 + i * 0.35)}>'
                       + text(76, y + 5, sha, t, 15, t["accent"])
                       + f'<text x="160" y="{y+5}" font-size="15" fill="{t["text"]}">{escape(item["message"])}'
                       + (f'<tspan fill="{t["muted"]}">{escape(head)}</tspan>' if head else "") + '</text>'
                       + text(w - 36, y + 5, item["when"], t, 13, t["muted"], anchor="end") + '</g>')
        return "".join(out)

    write("about", w, h, "git log: " + "; ".join(i["message"] for i in items), draw)


# ---- 3 · stack ----------------------------------------------------------------------
def stack() -> None:
    tools = CONFIG["stack"]
    per, tw, th, gap = 8, 136, 104, 12
    rows = math.ceil(len(tools) / per)
    w, h = FULL, 92 + rows * th + (rows - 1) * gap + 34
    x0 = (w - (per * tw + (per - 1) * gap)) / 2

    def draw(t, theme):
        out = [title(x0, 52, "Stack", t)]
        for i, (name, slug) in enumerate(tools):
            r, c = divmod(i, per)
            x, y = x0 + c * (tw + gap), 80 + r * (th + gap)
            out.append(f'<g class="fl" {d(0.2 + i * 0.12)}>'
                       f'<rect x="{x}" y="{y}" width="{tw}" height="{th}" rx="12" fill="{t["panel"]}"/>'
                       + icon(slug, x + tw / 2 - 17, y + 20, 34, t["text"])
                       + text(x + tw / 2, y + th - 18, name, t, 13, anchor="middle") + '</g>')
        return "".join(out)

    write("stack", w, h, "Stack: " + ", ".join(n for n, _ in tools), draw)


# ---- 4 · stats + languages ------------------------------------------------------------
def stats_card(stats: dict, sample: bool) -> None:
    w, h = HALF, 340
    keys = [("commits", "commits"), ("prs", "PRs"), ("issues", "issues"), ("stars", "stars"), ("repos", "repos")]
    top = max(1, max(stats[k] for k, _ in keys))
    base, bs, gapx = 284, 15, 112

    def draw(t, theme):
        out = [title(36, 52, "GitHub stats", t)]
        for i, (k, label) in enumerate(keys):
            n = stats[k]
            blocks = max(1, round(1 + 8 * math.log10(n + 1) / math.log10(top + 1))) if n else 1
            x = 62 + i * gapx
            for b in range(blocks):
                for col in range(2):
                    lv = 0 if not n else (4 if b >= blocks - 2 else 3 if b >= blocks * .55 else 2 if b >= blocks * .25 else 1)
                    out.append(f'<g class="dr" {d(0.3 + i * 0.2 + b * 0.07)}>'
                               + sq(x + col * (bs + 3), base - (b + 1) * (bs + 3), bs, t["sq"][lv], cls=None, r=3) + '</g>')
            out.append(f'<g class="o" {d(0.5 + i * 0.2 + blocks * 0.07)}>'
                       + text(x + bs + 1.5, base - blocks * (bs + 3) - 12, f"{n:,}", t, 20, weight=700, anchor="middle") + '</g>')
            out.append(text(x + bs + 1.5, base + 24, label, t, 12, t["muted"], anchor="middle"))
        if sample:
            out.append(sample_label(w, h, t))
        return "".join(out)

    label = ", ".join(f"{stats[k]:,} {l}" for k, l in keys)
    write("stats", w, h, f"GitHub stats: {label}", draw)


def languages_card(stats: dict, sample: bool) -> None:
    w, h = HALF, 340
    langs = stats["languages"]
    total = sum(langs.values()) or 1
    top = [(k, v) for k, v in langs.items() if k != "Other"][:4]
    pct = [(k, round(100 * v / total)) for k, v in top]
    used = sum(p for _, p in pct)
    if used < 100:
        pct.append(("Other", 100 - used))
    elif used > 100:
        k, p = pct[-1]
        pct[-1] = (k, p - (used - 100))

    def draw(t, theme):
        shades = [t["sq"][4], t["sq"][3], t["sq"][2], t["sq"][1], t["other"]] if theme == "light" else \
                 [t["sq"][4], t["sq"][3], t["sq"][2], t["sq"][1], t["other"]]
        out = [title(36, 52, "Languages", t)]
        cells = []
        for li, (_, p) in enumerate(pct):
            color = t["other"] if pct[li][0] == "Other" else shades[li]
            cells += [color] * p
        cells = (cells + [t["sq"][0]] * 100)[:100]
        s, g, x0, y0 = 19, 4, 36, 80
        for i, color in enumerate(cells):
            r, c = divmod(i, 10)
            out.append(sq(x0 + c * (s + g), y0 + r * (s + g), s, t["sq"][0], cls=None, r=3))
            out.append(sq(x0 + c * (s + g), y0 + r * (s + g), s, color, delay=0.2 + i * 0.022, r=3))
        for li, (name, p) in enumerate(pct):
            y = 100 + li * 40
            color = t["other"] if name == "Other" else shades[li]
            out.append(f'<g class="sl" {d(0.6 + li * 0.2)}>' + sq(296, y - 11, 13, color, cls=None, r=3)
                       + text(320, y, name, t, 14) + text(w - 36, y, f"{p}%", t, 13, t["muted"], anchor="end") + '</g>')
        if sample:
            out.append(sample_label(w, h, t))
        return "".join(out)

    write("languages", w, h, "Languages: " + ", ".join(f"{k} {p}%" for k, p in pct), draw)


# ---- 5 · streak -----------------------------------------------------------------------
def streak_card(days: list[dict]) -> None:
    info = streaks(days)
    w, h = FULL, 250
    first = dt.date.fromisoformat(days[0]["date"])
    lead = (first.weekday() + 1) % 7
    top = max(x["count"] for x in days) or 1
    ls, le = info["longest_range"]
    step, cell, gx, gy = 15.2, 12, 36, 76

    def fmt(a, b):
        return f"{a} to {b}" if a and b else "no streak yet"

    def draw(t, theme):
        out = [title(36, 52, "Every day, one square", t)]
        lit = []
        for i, day in enumerate(days):
            col, row = divmod(i + lead, 7)
            x, y = gx + col * step, gy + row * step
            lv = level(day["count"], top)
            out.append(sq(x, y, cell, t["sq"][0], cls=None, r=2.5))
            if lv:
                out.append(sq(x, y, cell, t["sq"][lv], delay=0.1 + col * 0.03 + row * 0.01, r=2.5))
            if ls and ls <= day["date"] <= le:
                lit.append((x, y))
        for k, (x, y) in enumerate(lit):
            out.append(f'<rect class="q" {d(2.4 + k * 0.12)} x="{x-1.5:.1f}" y="{y-1.5:.1f}" width="{cell+3}" height="{cell+3}" '
                       f'rx="3.5" fill="{t["sq"][4]}" stroke="{t["bg"]}" stroke-width="1"/>')
        sx = 940
        rows = [(f"{info['total']:,}", "contributions", "in the last year"),
                (str(info["current"]), "day current streak", fmt(*info["current_range"])),
                (str(info["longest"]), "day longest streak", fmt(ls, le))]
        for i, (big, small, sub) in enumerate(rows):
            y = 100 + i * 56
            out.append(f'<g class="sl" {d(0.8 + i * 0.25)}>' + text(sx, y, big, t, 28, t["accent"], 700)
                       + text(sx + 96, y - 9, small, t, 13) + text(sx + 96, y + 8, sub, t, 10, t["muted"]) + '</g>')
        return "".join(out)

    write("streak", w, h, f"{info['total']:,} contributions in the last year, current streak {info['current']} days, "
                          f"longest streak {info['longest']} days", draw)


# ---- 6 · month by month ------------------------------------------------------------------
def months_card(days: list[dict]) -> None:
    monthly: dict[str, int] = {}
    for day in days:
        monthly[day["date"][:7]] = monthly.get(day["date"][:7], 0) + day["count"]
    months = sorted(monthly.items())[-12:]
    top = max(1, max(v for _, v in months))
    w, h = FULL, 330
    base, s, g = 270, 14, 3
    col_w = (w - 72) / len(months)

    def draw(t, theme):
        out = [title(36, 52, "Month by month", t)]
        for i, (month, v) in enumerate(months):
            blocks = 0 if not v else max(1, round(10 * v / top))
            cx = 36 + col_w * i + col_w / 2
            x = cx - s - g / 2
            if not blocks:
                out.append(f'<rect x="{x}" y="{base-3}" width="{2*s+g}" height="3" rx="1.5" fill="{t["sq"][0]}"/>')
            for b in range(blocks):
                lv = 4 if v == top else 3 if b >= 6 else 2 if b >= 3 else 1
                for c in range(2):
                    out.append(f'<g class="dr" {d(0.2 + i * 0.12 + b * 0.05)}>'
                               + sq(x + c * (s + g), base - (b + 1) * (s + g), s, t["sq"][lv], cls=None, r=3) + '</g>')
            out.append(f'<g class="o" {d(0.4 + i * 0.12 + blocks * 0.05)}>'
                       + text(cx, base - blocks * (s + g) - 12, f"{v:,}", t, 12, t["muted"] if v != top else t["accent"],
                              700 if v == top else 400, "middle") + '</g>')
            label = dt.date.fromisoformat(month + "-01").strftime("%b")
            out.append(text(cx, base + 26, label, t, 12, t["muted"], anchor="middle"))
        return "".join(out)

    write("months", w, h, "Contributions month by month: " + ", ".join(f"{m} {v}" for m, v in months), draw)


# ---- 7 · build / automate / explore tiles (kept animations: tile bounce, sheen, ring, count-up)
def count_up(num: str, word: str, x, y, attrs: str, begin: float, dur=1.1, frames=18) -> str:
    m = re.match(r"([\d.]+)(.*)", num)
    val, suf = float(m.group(1)), m.group(2)
    tail = f' <tspan font-style="italic">{escape(word)}</tspan>'
    final = f'<text class="cf" x="{x}" y="{y}" {attrs} opacity="0">{escape(num)}{tail}<set attributeName="opacity" to="1" begin="{begin + dur:.3f}s"/></text>'
    if STATIC:
        return f'<text x="{x}" y="{y}" {attrs}>{escape(num)}{tail}</text>'
    out = []
    for i in range(frames):
        e = 1 - (1 - i / frames) ** 3
        on, off = begin + dur * i / frames, begin + dur * (i + 1) / frames
        out.append(f'<text class="cu" x="{x}" y="{y}" {attrs} opacity="0">{val * e:.0f}{escape(suf)}{tail}'
                   f'<set attributeName="opacity" to="1" begin="{on:.3f}s"/><set attributeName="opacity" to="0" begin="{off:.3f}s"/></text>')
    return "".join(out) + final


def world_tiles(stats: dict, sample: bool) -> None:
    w, h = 420, 200
    for i, world in enumerate(CONFIG["worlds"]):
        num = str(stats["repos"]) if world["num"] == "repos" else world["num"]
        delay = 0.2 + i * 0.25
        show_sample = sample and world["num"] == "repos"

        def draw(t, theme, world=world, num=num, delay=delay, show_sample=show_sample):
            return (f'<defs><clipPath id="c"><rect width="{w}" height="{h}" rx="14"/></clipPath>'
                    f'<linearGradient id="gl" x1="0" x2="1"><stop offset="0" stop-color="{t["accent"]}" stop-opacity="0"/>'
                    f'<stop offset=".5" stop-color="{t["accent"]}" stop-opacity=".12"/><stop offset="1" stop-color="{t["accent"]}" stop-opacity="0"/></linearGradient></defs>'
                    f'<g class="ti" {d(delay)}><g clip-path="url(#c)">'
                    f'<circle class="rg" style="animation-delay:{delay + .5:.2f}s" cx="{w-50}" cy="{h-46}" r="60" fill="none" stroke="{t["accent"]}" stroke-opacity=".5" stroke-width="2"/>'
                    f'<rect class="sh" style="animation-delay:{delay + 1.4:.2f}s" x="0" y="-20" width="90" height="{h+40}" fill="url(#gl)" transform="translate(-300 0)"/></g>'
                    + text(28, 44, world["label"], t, 14, t["accent"], 700)
                    + f'<g class="ai" {d(delay + .5)}><text class="n" style="animation-delay:{delay + 1.3:.2f}s" x="{w-44}" y="44" font-size="16" fill="{t["accent"]}">&#8594;</text></g>'
                    + f'<g class="ro" {d(delay + .45)}>'
                    + count_up(num, world["word"], 26, 110, f'font-size="40" font-weight="700" fill="{t["text"]}"', delay + .45)
                    + '</g>' + text(28, 152, world["blurb"], t, 13, t["muted"])
                    + (sample_label(w, h, t) if show_sample else "") + '</g>')

        write(f"world-{world['file']}", w, h, f'{world["label"]}: {num} {world["word"]}. {world["blurb"]}', draw)


# ---- 8 · projects ---------------------------------------------------------------------------
def projects() -> None:
    def heading(t, theme):
        out = [title(36, 58, "What I’m building", t, 26)]
        for i in range(5):
            out.append(sq(FULL - 36 - (5 - i) * 32, 36, 26, t["sq"][i], delay=0.2 + i * 0.12, r=5))
        return "".join(out)

    write("building", FULL, 92, "What I’m building", heading)
    w, h = HALF, 190
    for p in CONFIG["projects"]:
        bits = hashlib.sha1(p["name"].encode()).digest()

        def draw(t, theme, p=p, bits=bits):
            out = [f'<g class="sl" {d(0.2)}>' + title(32, 52, p["name"], t, 22) + '</g>']
            out.append(f'<g class="o" {d(0.4)}>' + text(32, 88, p["description"], t, 13, t["muted"]) + '</g>')
            x = 32
            for k, tag in enumerate(p["tags"]):
                tw = len(tag) * 8 + 24
                out.append(f'<g class="q" {d(0.6 + k * 0.15)}><rect x="{x}" y="128" width="{tw}" height="28" rx="6" fill="{t["panel"]}"/>'
                           + text(x + tw / 2, 147, tag, t, 12, anchor="middle") + '</g>')
                x += tw + 10
            for k in range(9):
                r, c = divmod(k, 3)
                out.append(sq(w - 112 + c * 25, 28 + r * 25, 21, t["sq"][1 + bits[k] % 4], delay=0.2 + k * 0.08, r=4))
            out.append(text(w - 32, h - 22, "↗", t, 16, t["accent"], anchor="end"))
            return "".join(out)

        write(f"project-{p['slug']}", w, h, f'{p["name"]}: {p["description"]}', draw)


# ---- 9 · links + footer -------------------------------------------------------------------
def links() -> None:
    w, h = 300, 76
    for i, link in enumerate(CONFIG["links"]):
        def draw(t, theme, link=link, i=i):
            if link["icon"] == "github":
                mark = icon("github", 28, 26, 24, t["text"])
            else:
                mark = "".join(sq(28 + (k % 2) * 13, 26 + (k // 2) * 13, 11, t["sq"][[3, 1, 2, 4][(k + i) % 4]], delay=0.2 + k * 0.1, r=2)
                               for k in range(4))
            return (mark + text(74, 45, link["label"], t, 17, weight=700)
                    + f'<g class="ai" {d(0.4)}><text class="n" x="{w-34}" y="46" font-size="16" fill="{t["accent"]}">↗</text></g>')

        write(f"link-{link['slug']}", w, h, link["label"], draw)


def footer() -> None:
    w, h = FULL, 150
    n, s, g = 48, 21, 4.5

    def draw(t, theme):
        out = [text(36, 50, "$ git push origin main", t, 17, weight=700)]
        for i in range(n):
            lv = 1 if i < n * .3 else 2 if i < n * .55 else 3 if i < n * .8 else 4
            out.append(sq(36 + i * (s + g), 72, s, t["sq"][0], cls=None, r=4))
            out.append(sq(36 + i * (s + g), 72, s, t["sq"][lv], delay=0.3 + i * 0.06, r=4))
        out.append(f'<g class="sl" {d(0.4 + n * 0.06)}>' + sq(36, 116, 11, t["accent"], cls=None, r=2)
                   + text(56, 126, "Everything up-to-date", t, 14, t["muted"]) + '</g>')
        return "".join(out)

    write("footer", w, h, "git push origin main: Everything up-to-date", draw)


# ---- README ------------------------------------------------------------------------------
def picture(name: str, width: str, alt: str, url: str | None = None) -> str:
    img = (f'<picture><source media="(prefers-color-scheme: dark)" srcset="./cards/{name}-dark.svg">'
           f'<img src="./cards/{name}-light.svg" width="{width}" alt="{escape(alt)}"></picture>')
    return f'<a href="{escape(url)}">{img}</a>' if url else img


def readme(stats: dict) -> None:
    user = CONFIG["username"]
    gh = f"https://github.com/{user}"
    portfolio = next((l["url"] for l in CONFIG["links"] if l["slug"] == "portfolio"), gh)
    worlds = "".join(picture(f"world-{x['file']}", "32%", f"{x['label']}: {x['blurb']}", portfolio) for x in CONFIG["worlds"])
    projs = CONFIG["projects"]
    rows = []
    for k in range(0, len(projs), 2):
        rows.append("".join(picture(f"project-{p['slug']}", "49%", f"{p['name']}: {p['description']}", f"{gh}/{p['repo']}")
                            for p in projs[k:k + 2]))
    link_row = "".join(picture(f"link-{l['slug']}", "23%", l["label"], l["url"]) for l in CONFIG["links"])
    parts = [
        "<!-- Generated by scripts/render_squares.py from profile.json. Edit profile.json, not this file. -->",
        '<div align="center">',
        picture("header", "100%", f'{" ".join(CONFIG["name_lines"]).title()}, {CONFIG["role"]}, {CONFIG["location"]}', portfolio),
        picture("about", "100%", "git log: about me"),
        picture("stack", "100%", "Stack: " + ", ".join(n for n, _ in CONFIG["stack"])),
        picture("stats", "49%", "GitHub stats") + picture("languages", "49%", "Languages"),
        picture("streak", "100%", "Contribution graph and streaks"),
        picture("months", "100%", "Contributions month by month"),
        worlds,
        picture("building", "100%", "What I’m building"),
        *rows,
        link_row,
        picture("footer", "100%", "git push origin main: Everything up-to-date"),
        "</div>",
        "",
    ]
    (ROOT / "README.md").write_text("\n\n".join(parts), encoding="utf-8")
    print("wrote README.md")


def main() -> None:
    stats, sample = load_stats()
    days = load_days()
    header()
    about()
    stack()
    stats_card(stats, sample)
    languages_card(stats, sample)
    streak_card(days)
    months_card(days)
    world_tiles(stats, sample)
    projects()
    links()
    footer()
    readme(stats)


if __name__ == "__main__":
    main()
