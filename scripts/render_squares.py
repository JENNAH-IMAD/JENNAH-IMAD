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
# squares: empty -> full.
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
@keyframes nameA{{0%,42%{{opacity:1}}48%,94%{{opacity:0}}100%{{opacity:1}}}}
@keyframes nameB{{0%,44%{{opacity:0}}50%,92%{{opacity:1}}98%,100%{{opacity:0}}}}
@keyframes caret{{0%,49%{{opacity:1}}50%,100%{{opacity:0}}}}
@keyframes type{{0%{{transform:scaleX(1)}}12%,86%{{transform:scaleX(0)}}92%,100%{{transform:scaleX(1)}}}}
@keyframes wave{{0%,100%{{transform:none}}50%{{transform:translateY(-5px)}}}}
@keyframes eq{{0%,100%{{transform:scaleY(.25)}}50%{{transform:scaleY(1)}}}}
@keyframes up{{0%{{opacity:0;transform:translateY(40px)}}6%,100%{{opacity:1;transform:none}}}}
@keyframes inr{{0%{{opacity:0;transform:translateX(60px)}}8%,100%{{opacity:1;transform:none}}}}
@keyframes scroll{{0%,20%{{transform:none}}45%,70%{{transform:translateY(-32px)}}95%,100%{{transform:none}}}}
@keyframes cur{{0%{{transform:translate(0,0)}}25%{{transform:translate(140px,60px)}}50%{{transform:translate(260px,20px)}}75%{{transform:translate(90px,150px)}}100%{{transform:translate(0,0)}}}}
@keyframes halo{{0%{{opacity:.8;transform:scale(1)}}100%{{opacity:0;transform:scale(1.6)}}}}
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
.na{{animation:nameA 12s ease-in-out infinite both}}
.nb{{opacity:0;animation:nameB 12s ease-in-out infinite both}}
.ca{{animation:caret 1s steps(1) infinite}}
.ty{{transform-box:fill-box;transform-origin:right;animation:type {CYCLE}s steps(18) infinite both}}
.wv{{transform-box:fill-box;animation:wave 2.4s ease-in-out infinite}}
.ha{{transform-box:fill-box;transform-origin:center;animation:halo 1.8s ease-out infinite}}
.eq{{transform-box:fill-box;transform-origin:center;animation:eq 1.1s ease-in-out infinite}}
.up{{opacity:0;transform-box:fill-box;animation:up 1s cubic-bezier(.2,.8,.2,1) both}}
.inr{{opacity:0;transform-box:fill-box;animation:inr 1.2s cubic-bezier(.2,.8,.2,1) both}}
.scr{{animation:scroll 9s ease-in-out infinite}}
.cur{{animation:cur 8s ease-in-out infinite}}
@media (prefers-reduced-motion: reduce){{.q,.o,.dr,.fl,.sl,.br,.code-turn,.ti,.ai,.n,.ro,.live,.na,.wv{{animation:none!important;opacity:1!important;transform:none!important}}.up,.inr,.eq,.scr,.cur{{animation:none!important;opacity:1!important;transform:none!important}}.sh,.rg,.cu,.nb,.ty,.ha{{display:none}}.cf{{opacity:1!important}}.ca{{animation:none}}}}
"""
STATIC_CSS = ".q,.o,.dr,.fl,.sl,.br,.code-turn,.ti,.ai,.n,.ro,.live,.na,.wv,.ca,.up,.inr,.eq,.scr,.cur{animation:none!important;opacity:1!important;transform:none!important}.sh,.rg,.cu,.nb,.ty,.ha{display:none}.cf{opacity:1!important}"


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
        "doc": "M6 2h9l5 5v15H6zM14 2v6h6M9 13h8M9 17h8",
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
    "m": ["00000", "00000", "11010", "10101", "10101", "10101", "10101"],
    "i": ["00100", "00000", "01100", "00100", "00100", "00100", "01110"],
    "x": ["00000", "00000", "10001", "01010", "00100", "01010", "10001"],
    " ": ["00000"] * 7,
}

def logo_levels(n: int = 40) -> list[list[int]]:
    """The </> logo on an n x n grid: 0 = outside, 1..3 = disc (inner to edge), 6 = logo stroke."""
    from PIL import ImageDraw
    k = 12  # supersampling
    img = Image.new("L", (n * k, n * k), 0)
    dr = ImageDraw.Draw(img)
    # the logo path (M27 31 8 52l19 21 M64 31l19 21-19 21 M56 15 36 89), centred on the grid
    sc, ox, oy = 0.33 * k, (20 - 45.5 * 0.33) * k, (20 - 52 * 0.33) * k
    pts = lambda seq: [(ox + x * sc, oy + y * sc) for x, y in seq]
    for seq in ([(27, 31), (8, 52), (27, 73)], [(64, 31), (83, 52), (64, 73)], [(56, 15), (36, 89)]):
        dr.line(pts(seq), fill=255, width=int(2.6 * k), joint="curve")
        for x, y in pts(seq):
            r = 1.3 * k
            dr.ellipse((x - r, y - r, x + r, y + r), fill=255)
    small = img.resize((n, n), Image.BOX).load()
    grid = []
    for row in range(n):
        line = []
        for col in range(n):
            dist = math.hypot(col + .5 - n / 2, row + .5 - n / 2)
            if small[col, row] > 110:
                line.append(6)
            elif dist <= n / 2 - .3:
                line.append(1 if dist < n * .3 else 2 if dist < n * .42 else 3)
            else:
                line.append(0)
        grid.append(line)
    return grid


def header(stats: dict, sample: bool, days: list[dict]) -> None:
    w, h = FULL, 420
    grid = logo_levels()
    lines = [s.upper() for s in CONFIG["name_lines"]]
    cols = max(len(s) for s in lines) * 6 + 1
    rows = len(lines) * 8 + 1

    def pixels(words: list[str], top: int) -> set:
        out = set()
        for li, word in enumerate(words):
            left = 1 + (cols - 1 - len(word) * 6) // 2 if len(words) == 1 else 1
            for ci, ch in enumerate(word):
                glyph = FONT5x7.get(ch) or FONT5x7.get(ch.upper()) or FONT5x7[" "]
                for r, bits in enumerate(glyph):
                    for c, b in enumerate(bits):
                        if b == "1":
                            out.add((top + li * 8 + r, left + ci * 6 + c))
        return out

    lit = pixels(lines, 1)
    brand = CONFIG.get("brand")
    lit_b = pixels([brand], (rows - 7) // 2) if brand else set()
    nx, ny = 440, 36
    step_n = min((w - nx - 40) / cols, 236 / rows)
    cell_n = step_n * 0.82
    info = streaks(days)
    live = [f"{stats['repos']} repos", f"{stats['commits']:,} commits", f"{info['total']:,} contributions",
            f"{info['current']}-day streak"]

    def draw(t, theme):
        out = []
        # the </> logo in squares, where the photo was: rippling build, sheen, and the kept spin
        step, cell, lx, ly = 8.6, 7.4, 36, 36
        c = 20 * step
        out.append(f'<defs><pattern id="pg" x="{lx}" y="{ly}" width="{step}" height="{step}" patternUnits="userSpaceOnUse">'
                   f'<rect width="{cell}" height="{cell}" rx="1.6" fill="{t["sq"][0]}"/></pattern>'
                   f'<clipPath id="lg"><circle cx="{lx + c}" cy="{ly + c}" r="{c}"/></clipPath>'
                   f'<linearGradient id="gl" x1="0" x2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
                   f'<stop offset=".5" stop-color="#fff" stop-opacity="{.4 if theme == "dark" else .55}"/>'
                   f'<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
                   f'</defs>')
        out.append(f'<rect x="{lx}" y="{ly}" width="{40*step}" height="{40*step}" fill="url(#pg)"/>')
        out.append(f'<circle class="rg" cx="{lx + c}" cy="{ly + c}" r="{c - 6}" fill="none" stroke="{t["accent"]}" stroke-width="3"/>')
        disc = {1: t["sq"][1], 2: t["sq"][1], 3: t["sq"][2]} if theme == "dark" else {1: t["sq"][1], 2: t["sq"][1], 3: t["sq"][2]}
        rings: dict[int, list[str]] = {}
        strokes: dict[int, list[str]] = {}
        for row in range(40):
            for col in range(40):
                v = grid[row][col]
                if not v:
                    continue
                x, y = lx + col * step, ly + row * step
                if v == 6:
                    fill = t["sq"][4] if (row + col) % 7 else t["sq"][3]
                    strokes.setdefault(col // 2, []).append(sq(x, y, cell, fill, cls=None, r=1.6))
                else:
                    ring = int(math.hypot(col + .5 - 20, row + .5 - 20))
                    rings.setdefault(ring, []).append(sq(x, y, cell, disc[v], cls=None, r=1.6))
        out.append('<g class="code-turn">')
        for k, cells in sorted(rings.items()):
            out.append(f'<g class="o" {d(0.1 + k * 0.05)}>{"".join(cells)}</g>')
        for k, cells in sorted(strokes.items()):
            out.append(f'<g class="o" {d(1.1 + k * 0.06)}>{"".join(cells)}</g>')
        out.append('</g>')
        out.append(f'<g clip-path="url(#lg)"><rect class="sh" style="animation-delay:2.6s" x="{lx}" y="{ly - 20}" '
                   f'width="110" height="{40*step+40}" fill="url(#gl)" transform="translate(-300 0)"/></g>')
        # name on a contribution graph
        # the name stays crisp on plain squares; it alternates with the brand name in a column wave
        out.append(f'<defs><pattern id="ng" x="{nx}" y="{ny}" width="{step_n:.3f}" height="{step_n:.3f}" patternUnits="userSpaceOnUse">'
                   f'<rect width="{cell_n:.2f}" height="{cell_n:.2f}" rx="2" fill="{t["sq"][0]}"/></pattern></defs>'
                   f'<rect x="{nx}" y="{ny}" width="{cols*step_n:.1f}" height="{rows*step_n:.1f}" fill="url(#ng)"/>')
        for cls, cells in (("na", lit), ("nb", lit_b)):
            if not cells:
                continue
            by_col: dict[int, list[str]] = {}
            for (r, cc) in cells:
                by_col.setdefault(cc, []).append(sq(nx + cc * step_n, ny + r * step_n, cell_n, t["sq"][4], cls=None, r=2))
            for cc, group in sorted(by_col.items()):
                extra = f' {d(cc * 0.03)}' if lit_b else ""
                out.append(f'<g class="{cls if lit_b else ""}"{extra}>{"".join(group)}</g>')
        if lit_b:
            out.append(f'<g clip-path="url(#nmc)"><rect class="sh" style="animation-delay:5.2s" x="{nx}" y="{ny-20}" width="120" '
                       f'height="{rows*step_n+40:.0f}" fill="url(#gl)" transform="translate(-300 0)"/></g>'
                       f'<defs><clipPath id="nmc"><rect x="{nx}" y="{ny}" width="{cols*step_n:.1f}" height="{rows*step_n:.1f}"/></clipPath></defs>')
        ty = ny + rows * step_n + 40
        out.append(f'<g class="sl" {d(3.2)}>{text(nx, ty, CONFIG["role"], t, 24, weight=700)}</g>')
        out.append(f'<g class="sl" {d(3.4)}>{text(nx, ty + 30, CONFIG["location"], t, 15, t["muted"])}</g>')
        # live numbers, refreshed by the workflow
        x = nx
        out.append(f'<rect class="live" x="{x}" y="{ty + 52}" width="10" height="10" rx="2.5" fill="{t["accent"]}"/>')
        x += 22
        for k, item in enumerate(live):
            tw = len(item) * 8.4 + 22
            out.append(f'<g class="q" {d(3.6 + k * 0.15)}><rect x="{x}" y="{ty + 44}" width="{tw:.0f}" height="26" rx="6" fill="{t["panel"]}"/>'
                       + text(x + tw / 2, ty + 62, item, t, 13, anchor="middle") + '</g>')
            x += tw + 8
        if CONFIG.get("open_to_work"):
            bx, by = w - 196, 26
            out.append(f'<g class="q" {d(3.9)}><rect x="{bx}" y="{by}" width="166" height="32" rx="16" fill="{t["panel"]}" stroke="{t["accent"]}"/>'
                       f'<circle class="ha" cx="{bx + 20}" cy="{by + 16}" r="6" fill="{t["accent"]}"/>'
                       f'<circle cx="{bx + 20}" cy="{by + 16}" r="5" fill="{t["accent"]}"/>'
                       + text(bx + 36, by + 21, "Open to work", t, 13, weight=700) + '</g>')
        if sample:
            out.append(sample_label(w, h, t))
        return "".join(out)

    write("header", w, h, f'{" ".join(CONFIG["name_lines"])}, {CONFIG["role"]}, {CONFIG["location"]}. ' + ", ".join(live), draw)


# ---- 2 · about (git log) ------------------------------------------------------------
def about() -> None:
    items = CONFIG["about"]
    w, h = FULL, 96 + len(items) * 44

    def draw(t, theme):
        cmd = "$ git log --graph"
        out = [text(36, 48, cmd, t, 15, t["muted"]),
               f'<rect class="ty" x="36" y="32" width="{len(cmd) * 9.1:.0f}" height="22" fill="{t["bg"]}"/>',
               f'<rect class="ca" x="{36 + len(cmd) * 9.1 + 4:.0f}" y="35" width="9" height="17" fill="{t["accent"]}"/>']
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
    per, th, gap = 9, 104, 12
    tw = (FULL - 108 - (per - 1) * gap) / per
    rows = math.ceil(len(tools) / per)
    w, h = FULL, 92 + rows * th + (rows - 1) * gap + 34
    x0 = (w - (per * tw + (per - 1) * gap)) / 2

    def draw(t, theme):
        out = [title(x0, 52, "Stack", t)]
        for i, (name, slug) in enumerate(tools):
            r, c = divmod(i, per)
            x, y = x0 + c * (tw + gap), 80 + r * (th + gap)
            out.append(f'<g class="fl" {d(0.2 + i * 0.12)}>'
                       f'<rect x="{x:.1f}" y="{y}" width="{tw:.1f}" height="{th}" rx="12" fill="{t["panel"]}"/>'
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


# ---- 8 · projects (picked automatically from your most recently pushed repos) ---------------
def project_list(stats: dict) -> list[dict]:
    """Newest work first. Notes in profile.json fill in names, descriptions and tags."""
    notes = {n["repo"].lower(): n for n in CONFIG["projects"]}
    hidden = {r.lower() for r in CONFIG.get("hide_repos", [])}
    repos = [r for r in stats.get("repo_list", []) if r["name"].lower() not in hidden]
    if not repos:  # no fetched data yet: the projects from profile.json
        return [{**n, "url": f"https://github.com/{CONFIG['username']}/{n['repo']}", "language": "", "updated": "",
                 "shots": n.get("shots"), "scene": n.get("scene")}
                for n in CONFIG["projects"]][:4]
    out = []
    for r in repos[:CONFIG.get("project_count", 4)]:
        note = notes.get(r["name"].lower(), {})
        tags = note.get("tags") or r["topics"][:3] or ([r["language"]] if r["language"] else [])
        out.append({"slug": re.sub(r"[^a-z0-9]+", "-", r["name"].lower()).strip("-"),
                    "name": note.get("name") or r["name"].replace("-", " "),
                    "description": note.get("description") or r["description"] or "",
                    "tags": tags, "url": r["url"], "language": r["language"], "updated": r["pushed_at"][:10],
                    "shots": note.get("shots"), "scene": note.get("scene")})
    return out


def wrap(s: str, n: int) -> list[str]:
    lines, line = [], ""
    for word in s.split():
        if line and len(line) + 1 + len(word) > n:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return lines + [line] if line else lines


def projects(items: list[dict], stats: dict) -> None:
    count = len(stats.get("repo_list", [])) or None

    def heading(t, theme):
        out = [title(36, 58, "What I’m building", t, 26)]
        if count:
            out.append(text(36 + 330, 57, f"{count} public repos · newest activity first", t, 13, t["muted"]))
        for i in range(5):
            out.append(sq(FULL - 36 - (5 - i) * 32, 36, 26, t["sq"][i], delay=0.2 + i * 0.12, r=5))
        return "".join(out)

    write("building", FULL, 92, "What I’m building", heading)
    w, h = FULL, 400
    for slot, p in enumerate(items):
        def draw(t, theme, p=p, slot=slot):
            name = p["name"] if len(p["name"]) <= 26 else p["name"][:25] + "…"
            out = [f'<g class="sl" {d(0.2)}>' + text(36, 52, f"0{slot + 1}", t, 13, t["accent"], 700)
                   + title(36, 90, name, t, 28) + '</g>']
            for k, line in enumerate(wrap(p["description"], 40)[:4] or [f"Updated {p['updated']}"]):
                out.append(f'<g class="o" {d(0.4 + k * .1)}>' + text(36, 132 + k * 22, line, t, 14, t["muted"]) + '</g>')
            x, y = 36, 250
            for k, tag in enumerate(p["tags"][:4]):
                tw = len(tag) * 8 + 24
                if x + tw > 470:
                    x, y = 36, y + 38
                out.append(f'<g class="q" {d(0.6 + k * 0.15)}><rect x="{x}" y="{y}" width="{tw}" height="28" rx="6" fill="{t["panel"]}"/>'
                           + text(x + tw / 2, y + 19, tag, t, 12, anchor="middle") + '</g>')
                x += tw + 10
            meta = " · ".join(v for v in (p.get("language"), f"updated {p['updated']}" if p.get("updated") else "") if v)
            out.append(text(36, h - 32, meta, t, 12, t["muted"]))
            out.append(text(470, h - 32, "View repo ↗", t, 13, t["accent"], 700, "end"))
            out.append(devices(p, t, theme, 520, 34))
            return "".join(out)

        write(f"project-{slot + 1}", w, h, f'{p["name"]}: {p["description"]}', draw)


# ---- device mockups: a desktop window and a phone beside it, per application ---------------------
SHOTS = DATA / "shots"


def scene_kind(p: dict) -> str:
    if p.get("scene"):
        return p["scene"]
    words = " ".join([p["name"], p["description"], *p["tags"]]).lower()
    for kind, keys in (("notes", ("note", "meeting studio", "whisper", "transcri")), ("chat", ("chat", "talk", "realtime")),
                       ("calendar", ("booking", "planner", "room", "calendar")), ("requests", ("request", "equipment", "approval")),
                       ("convert", ("pdf", "ocr", "invoice", "statement")), ("portfolio", ("portfolio", "personal"))):
        if any(k in words for k in keys):
            return kind
    return "dashboard"


def embedded(path: Path, x, y, w, h, clip: str | None = None) -> str:
    data = base64.b64encode(path.read_bytes()).decode()
    clip_attr = f'clip-path="url(#{clip})" ' if clip else ""
    return (f'<image x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMin slice" {clip_attr}'
            f'href="data:image/jpeg;base64,{data}"/>')


def ui(kind: str, t: dict, x: float, y: float, w: float, h: float, phone: bool) -> str:
    """A small animated sketch of the application's main screen."""
    a, m, pn, tx = t["accent"], t["muted"], t["panel"], t["text"]
    o = []
    bar = lambda bx, by, bw, bh=8, fill=None, extra="": f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh}" rx="{min(4, bh / 2)}" fill="{fill or pn}" {extra}/>'
    side = 0 if phone else w * .24
    if side:
        o.append(f'<rect x="{x}" y="{y}" width="{side:.1f}" height="{h}" fill="{pn}" opacity=".55"/>')
        for k in range(6):
            o.append(bar(x + 12, y + 22 + k * 24, side * (.5 + (k % 3) * .12), 7, m if k else a, 'opacity=".55"' if k else ""))
    cx, cw = x + side + (10 if phone else 18), w - side - (20 if phone else 36)
    o.append(bar(cx, y + 14, cw * .45, 12, tx, 'opacity=".9"'))
    top = y + 40
    if kind == "notes":
        o.append(f'<rect class="up" x="{cx}" y="{top}" width="{cw:.1f}" height="{64 if phone else 76}" rx="10" fill="{pn}"/>')
        o.append(f'<circle class="ha" cx="{cx + 22}" cy="{top + 24}" r="7" fill="{a}"/><circle cx="{cx + 22}" cy="{top + 24}" r="6" fill="{a}"/>')
        o.append(bar(cx + 38, top + 20, cw * .3, 8, tx, 'opacity=".8"'))
        n = 14 if phone else 30
        for k in range(n):
            bh = 8 + (k * 37 % 19)
            o.append(f'<rect class="eq" style="animation-delay:{(k % 7) * .13:.2f}s" x="{cx + 14 + k * (cw - 28) / n:.1f}" y="{top + 48 - bh / 2:.1f}" '
                     f'width="{max(2, (cw - 28) / n - 3):.1f}" height="{bh}" rx="1.5" fill="{a}"/>')
        for k in range(3 if phone else 4):
            yy = top + (78 if phone else 92) + k * 30
            o.append(f'<g class="q" {d(0.8 + k * .25)}>' + bar(cx, yy, cw, 22, pn) + bar(cx + 10, yy + 8, cw * (.4 + .1 * k), 6, m) + '</g>')
    elif kind == "chat":
        for k in range(5 if phone else 6):
            mine = k % 2
            bw = cw * (.55 if phone else .45) * (.7 + .1 * (k % 3))
            bx = cx + cw - bw if mine else cx
            yy = top + k * (34 if phone else 30)
            o.append(f'<g class="q" {d(0.4 + k * .5)}><rect x="{bx:.1f}" y="{yy}" width="{bw:.1f}" height="22" rx="10" fill="{a if mine else pn}"/>'
                     + bar(bx + 10, yy + 8, bw * .6, 6, "#fff" if mine else m, 'opacity=".7"') + '</g>')
        yy = y + h - 30
        o.append(bar(cx, yy, cw, 20, pn))
        for k in range(3):
            o.append(f'<circle class="live" style="animation-delay:{k * .2:.1f}s" cx="{cx + 16 + k * 10}" cy="{yy + 10}" r="3" fill="{m}"/>')
    elif kind == "calendar":
        cols, rows = (3, 5) if phone else (5, 6)
        gw, gh = cw / cols, (h - 60) / rows
        for r in range(rows):
            for c in range(cols):
                o.append(f'<rect x="{cx + c * gw + 2:.1f}" y="{top + r * gh + 2:.1f}" width="{gw - 4:.1f}" height="{gh - 4:.1f}" rx="4" fill="{pn}" opacity=".6"/>')
        for k, (c, r, span) in enumerate([(0, 1, 2), (1, 0, 1), (2, 2, 2), (1, 3, 1), (3, 1, 2), (4, 3, 2), (0, 4, 1)]):
            if c < cols and r + span <= rows:
                o.append(f'<rect class="dr" {d(0.4 + k * .3)} x="{cx + c * gw + 4:.1f}" y="{top + r * gh + 4:.1f}" width="{gw - 8:.1f}" '
                         f'height="{span * gh - 8:.1f}" rx="5" fill="{t["sq"][2 + k % 3]}"/>')
    elif kind == "requests":
        for k in range(5 if phone else 6):
            yy = top + k * (36 if phone else 32)
            o.append(f'<g class="sl" {d(0.3 + k * .2)}>' + bar(cx, yy, cw, 24, pn) + bar(cx + 10, yy + 9, cw * .35, 6, m) + '</g>')
            chip_x = cx + cw - 64
            o.append(f'<g class="na" {d(1 + k * .4)}><rect x="{chip_x}" y="{yy + 5}" width="54" height="14" rx="7" fill="{t["sq"][1]}"/></g>'
                     f'<g class="nb" {d(1 + k * .4)}><rect x="{chip_x}" y="{yy + 5}" width="54" height="14" rx="7" fill="{a}"/></g>')
    elif kind == "convert":
        pw = cw * (.4 if phone else .36)
        o.append(f'<rect class="up" x="{cx}" y="{top}" width="{pw:.1f}" height="{h - 60}" rx="6" fill="#fff" opacity=".92"/>')
        for k in range(8):
            o.append(bar(cx + 8, top + 12 + k * 16, pw * (.5 + (k * 13 % 5) / 10) - 16, 5, "#9aa0a6"))
        o.append(f'<text class="n" x="{cx + pw + (8 if phone else 18):.1f}" y="{top + (h - 60) / 2:.1f}" font-size="{14 if phone else 20}" fill="{a}">&#8594;</text>')
        gx = cx + pw + (22 if phone else 44)
        gc, gr = (3, 8) if phone else (4, 9)
        gw2 = (cx + cw - gx) / gc
        for r in range(gr):
            for c in range(gc):
                o.append(sq(gx + c * gw2, top + r * 15, min(gw2 - 4, 12) if phone else gw2 - 4, t["sq"][1 + (r + c) % 3], delay=0.6 + (r * gc + c) * .05, r=2)
                         if not phone else f'<rect class="q" {d(0.6 + (r * gc + c) * .05)} x="{gx + c * gw2:.1f}" y="{top + r * 15}" width="{gw2 - 4:.1f}" height="11" rx="2" fill="{t["sq"][1 + (r + c) % 3]}"/>')
    elif kind == "portfolio":
        o.append(bar(cx, top, cw * .7, 18, tx, 'class="sl"'))
        o.append(bar(cx, top + 26, cw * .5, 8, m))
        cols = 2 if phone else 3
        tw2 = (cw - (cols - 1) * 8) / cols
        for k in range(cols * 2):
            r, c = divmod(k, cols)
            o.append(f'<rect class="q" {d(0.5 + k * .2)} x="{cx + c * (tw2 + 8):.1f}" y="{top + 48 + r * 66}" width="{tw2:.1f}" height="58" rx="8" fill="{t["sq"][1 + k % 4]}"/>')
    else:
        for k in range(3):
            kw = (cw - 16) / 3
            o.append(f'<g class="q" {d(0.3 + k * .2)}>' + bar(cx + k * (kw + 8), top, kw, 40, pn) + bar(cx + k * (kw + 8) + 8, top + 12, kw * .4, 10, a) + '</g>')
        n = 8 if phone else 14
        for k in range(n):
            bh = 20 + (k * 29 % 60)
            o.append(f'<g class="dr" {d(0.6 + k * .08)}>' + bar(cx + k * cw / n, top + 140 - bh, cw / n - 5, bh, t["sq"][2 + k % 3]) + '</g>')
    if not phone:
        o.append(f'<g class="cur"><path transform="translate({x + w * .4:.0f} {y + h * .35:.0f})" d="M0 0v16l4-4 3 7 3-1-3-7h6z" fill="{tx}" stroke="{t["bg"]}" stroke-width="1"/></g>')
    return "".join(o)


def devices(p: dict, t: dict, theme: str, x0: float, y0: float) -> str:
    """Desktop window with the phone beside it, like a product shot. Real screenshots win when present."""
    slug = p.get("shots")
    desk_img = SHOTS / f"{slug}-desktop.jpg" if slug else None
    phone_img = SHOTS / f"{slug}-mobile.jpg" if slug else None
    kind = scene_kind(p)
    dw, dh = 600, 330
    pw, ph = 160, 300
    px, py = x0 + dw - 130, y0 + 30
    screen = "#0f1012" if (theme == "dark" or desk_img) else "#ffffff"
    st = dict(t)
    if screen == "#ffffff":
        st = {**t, "panel": t["sq"][0]}
    o = [f'<defs><clipPath id="dsk"><rect x="{x0}" y="{y0 + 30}" width="{dw}" height="{dh - 30}" rx="0"/></clipPath>'
         f'<clipPath id="phn"><rect x="{px + 8}" y="{py + 10}" width="{pw - 16}" height="{ph - 20}" rx="18"/></clipPath></defs>']
    # desktop window
    o.append(f'<g class="up" {d(0.3)}>'
             f'<rect x="{x0 - 1}" y="{y0 - 1}" width="{dw + 2}" height="{dh + 2}" rx="13" fill="{t["border"]}"/>'
             f'<rect x="{x0}" y="{y0}" width="{dw}" height="{dh}" rx="12" fill="{screen}"/>'
             f'<rect x="{x0}" y="{y0}" width="{dw}" height="30" rx="12" fill="{t["panel"]}"/>'
             f'<rect x="{x0}" y="{y0 + 18}" width="{dw}" height="12" fill="{t["panel"]}"/>'
             + "".join(f'<circle cx="{x0 + 18 + k * 16}" cy="{y0 + 15}" r="5" fill="{c}"/>' for k, c in enumerate((t["sq"][3], t["sq"][2], t["sq"][1])))
             + f'<rect x="{x0 + dw / 2 - 90}" y="{y0 + 8}" width="180" height="14" rx="7" fill="{t["bg"]}"/>'
             + text(x0 + dw / 2, y0 + 19, p["name"][:22], t, 10, t["muted"], anchor="middle"))
    if desk_img and desk_img.exists():
        o.append(embedded(desk_img, x0, y0 + 30, dw, dh - 30, "dsk"))
    else:
        o.append(f'<g clip-path="url(#dsk)">{ui(kind, {**st, "bg": screen}, x0, y0 + 30, dw, dh - 30, False)}</g>')
    o.append('</g>')
    # phone
    o.append(f'<g class="inr" {d(0.9)}>'
             f'<rect x="{px}" y="{py}" width="{pw}" height="{ph}" rx="26" fill="#0b0b0c" stroke="{t["border"]}" stroke-width="2"/>'
             f'<rect x="{px + 8}" y="{py + 10}" width="{pw - 16}" height="{ph - 20}" rx="18" fill="{screen}"/>')
    if phone_img and phone_img.exists():
        o.append(f'<g clip-path="url(#phn)"><g class="scr">{embedded(phone_img, px + 8, py + 10, pw - 16, (pw - 16) * 492 / 228)}</g></g>')
    else:
        o.append(f'<g clip-path="url(#phn)">{ui(kind, {**st, "bg": screen}, px + 8, py + 22, pw - 16, ph - 34, True)}</g>')
    o.append(f'<rect x="{px + pw / 2 - 22}" y="{py + 14}" width="44" height="8" rx="4" fill="#0b0b0c"/></g>')
    return "".join(o)


# ---- 8a · certifications ----------------------------------------------------------------------------
def certifications_card() -> None:
    certs = CONFIG.get("certifications", [])
    if not certs:
        return
    w, h = FULL, 118 + len(certs) * 46

    def draw(t, theme):
        out = [title(36, 52, "Certifications", t),
               text(w - 36, 52, f"{len(certs)} verified credentials", t, 13, t["muted"], anchor="end")]
        for i, c in enumerate(certs):
            y = 100 + i * 46
            mark = "".join(sq(36 + (k % 2) * 10, y - 18 + (k // 2) * 10, 8, t["sq"][[4, 3, 2, 3][(k + i) % 4]], delay=0.2 + i * .2 + k * .05, r=1.5)
                           for k in range(4))
            out.append(mark + f'<g class="sl" {d(0.3 + i * .2)}>'
                       + text(70, y, c["name"], t, 16, weight=700)
                       + text(70 + len(c["name"]) * 9.6 + 14, y, c["issuer"], t, 13, t["accent"], 700)
                       + text(w - 150, y, c["date"], t, 13, t["muted"], anchor="end")
                       + f'<rect x="{w - 132}" y="{y - 17}" width="96" height="24" rx="12" fill="{t["panel"]}"/>'
                       + text(w - 84, y - 1, "✓ verified", t, 12, t["accent"], 700, "middle") + '</g>')
        out.append(f'<g clip-path="url(#cc)"><rect class="sh" style="animation-delay:2.5s" x="0" y="0" width="140" height="{h}" '
                   f'fill="url(#cg)" transform="translate(-300 0)"/></g>'
                   f'<defs><clipPath id="cc"><rect width="{w}" height="{h}" rx="14"/></clipPath><linearGradient id="cg" x1="0" x2="1">'
                   f'<stop offset="0" stop-color="{t["accent"]}" stop-opacity="0"/><stop offset=".5" stop-color="{t["accent"]}" stop-opacity=".08"/>'
                   f'<stop offset="1" stop-color="{t["accent"]}" stop-opacity="0"/></linearGradient></defs>')
        return "".join(out)

    write("certifications", w, h, "Certifications: " + "; ".join(f'{c["name"]} ({c["issuer"]}, {c["date"]})' for c in certs), draw)


# ---- 8b · latest commits ----------------------------------------------------------------------
def commits_card(stats: dict) -> bool:
    commits = stats.get("recent_commits", [])[:5]
    if not commits:
        return False
    w, h = FULL, 96 + len(commits) * 40

    def draw(t, theme):
        out = [text(36, 48, "$ git log --all --oneline -5", t, 15, t["muted"]),
               f'<rect class="live" x="{w - 48}" y="38" width="12" height="12" rx="3" fill="{t["accent"]}"/>',
               text(w - 60, 49, "live", t, 12, t["muted"], anchor="end")]
        for i, c in enumerate(commits):
            y = 86 + i * 40
            when = dt.datetime.fromisoformat(c["date"].replace("Z", "+00:00")).strftime("%b %d")
            msg = c["message"] if len(c["message"]) <= 72 else c["message"][:71] + "…"
            out.append(sq(36, y - 13, 14, t["sq"][4 - min(3, i)], delay=0.2 + i * 0.25, r=3))
            out.append(f'<g class="sl" {d(0.3 + i * 0.25)}>' + text(64, y, c["sha"], t, 14, t["accent"])
                       + text(140, y, c["repo"], t, 14, weight=700)
                       + text(140 + len(c["repo"]) * 8.6 + 16, y, msg, t, 14, t["muted"])
                       + text(w - 36, y, when, t, 13, t["muted"], anchor="end") + '</g>')
        return "".join(out)

    write("commits", w, h, "Latest commits: " + "; ".join(f'{c["repo"]}: {c["message"]}' for c in commits), draw)
    return True


# ---- 8c · AI and experience ---------------------------------------------------------------------
def ai_card() -> None:
    items = CONFIG.get("ai", [])
    if not items:
        return
    w, h = FULL, 132 + len(items) * 50

    def draw(t, theme):
        out = [title(36, 52, "AI in my work", t)]
        # a small grid that "thinks": squares pulse in a loop
        rng = hashlib.sha256(b"ai").digest()
        for k in range(24):
            r, c = divmod(k, 8)
            out.append(f'<rect class="live" style="animation-delay:{(rng[k] % 16) / 10:.1f}s" x="{w - 36 - (8 - c) * 18}" y="{30 + r * 18}" '
                       f'width="14" height="14" rx="3" fill="{t["sq"][1 + rng[k] % 4]}"/>')
        for i, item in enumerate(items):
            y = 108 + i * 50
            out.append(sq(36, y - 15, 18, t["sq"][4 - i % 3], delay=0.3 + i * 0.25, r=4))
            out.append(f'<g class="sl" {d(0.4 + i * 0.25)}>' + text(70, y, item["name"], t, 16, weight=700)
                       + text(260, y, item["what"], t, 14, t["muted"])
                       + f'<rect x="{w - 36 - len(item["tag"]) * 8 - 24}" y="{y - 18}" width="{len(item["tag"]) * 8 + 24}" height="26" rx="6" fill="{t["panel"]}"/>'
                       + text(w - 36 - (len(item["tag"]) * 8 + 24) / 2, y, item["tag"], t, 12, t["accent"], 700, "middle") + '</g>')
        if CONFIG.get("ai_tools"):
            out.append(f'<g class="o" {d(0.6 + len(items) * 0.25)}>'
                       + text(36, h - 26, "+ " + CONFIG["ai_tools"], t, 13, t["muted"]) + '</g>')
        return "".join(out)

    write("ai", w, h, "AI in my work: " + "; ".join(f'{i["name"]}: {i["what"]}' for i in items), draw)


def experience_card() -> None:
    items = CONFIG.get("experience", [])
    if not items:
        return
    w, h = FULL, 316
    x0, x1, ly = 70, FULL - 70, 112
    gap = (x1 - x0) / max(1, len(items) - 1)

    def draw(t, theme):
        out = [title(36, 52, "Experience", t)]
        # the timeline is a row of squares lighting up from left to right
        n = int((x1 - x0) / 16) + 1
        for k in range(n):
            out.append(sq(x0 + k * 16 - 5, ly - 5, 10, t["sq"][0], cls=None, r=2))
            out.append(sq(x0 + k * 16 - 5, ly - 5, 10, t["sq"][2], delay=0.2 + k * 0.025, r=2))
        for i, item in enumerate(items):
            x = x0 + i * gap
            delay = 0.2 + (x - x0) / 16 * 0.025
            last = i == len(items) - 1
            anchor = "start" if i == 0 else "end" if last else "middle"
            if last:
                out.append(f'<circle class="ha" cx="{x}" cy="{ly}" r="14" fill="{t["accent"]}"/>')
            out.append(sq(x - 12, ly - 12, 24, t["sq"][4] if last else t["sq"][3], delay=delay, r=5))
            out.append(f'<g class="o" {d(delay + .1)}>'
                       + text(x if i else x - 12, ly + 48, item["year"], t, 22, t["accent"], 700, anchor if i else "start")
                       + text(x if i else x - 12, ly + 76, item["role"], t, 15, weight=700, anchor=anchor if i else "start")
                       + text(x if i else x - 12, ly + 98, item["org"], t, 13, t["muted"], anchor=anchor if i else "start")
                       + "".join(text(x if i else x - 12, ly + 120 + k * 18, part, t, 11, t["muted"], anchor=anchor if i else "start")
                                 for k, part in enumerate(item["what"].split(" · ")))
                       + '</g>')
        if CONFIG.get("education"):
            out.append(f'<g class="o" {d(1.6)}>' + sq(36, h - 36, 12, t["accent"], cls=None, r=2)
                       + text(58, h - 26, CONFIG["education"], t, 13, t["muted"]) + '</g>')
        return "".join(out)

    write("experience", w, h, "Experience: " + "; ".join(f'{i["year"]} {i["role"]}, {i["org"]}' for i in items), draw)


# ---- 9 · links + footer -------------------------------------------------------------------
def links() -> None:
    w, h = 240, 76
    for i, link in enumerate(CONFIG["links"]):
        def draw(t, theme, link=link, i=i):
            if link["icon"] in ("github", "doc"):
                mark = icon(link["icon"], 26, 26, 24, t["text"])
            else:
                mark = "".join(sq(28 + (k % 2) * 13, 26 + (k // 2) * 13, 11, t["sq"][[3, 1, 2, 4][(k + i) % 4]], delay=0.2 + k * 0.1, r=2)
                               for k in range(4))
            return (mark + text(66, 45, link["label"], t, 17, weight=700)
                    + f'<g class="ai" {d(0.4)}><text class="n" x="{w-34}" y="46" font-size="16" fill="{t["accent"]}">↗</text></g>')

        write(f"link-{link['slug']}", w, h, link["label"], draw)


def footer(stats: dict) -> None:
    w, h = FULL, 150
    stamp = stats.get("updated") or dt.date.today().isoformat()
    n, s, g = 47, 21, 4.5

    def draw(t, theme):
        out = [text(36, 50, "$ git push origin main", t, 17, weight=700)]
        for i in range(n):
            lv = 1 if i < n * .3 else 2 if i < n * .55 else 3 if i < n * .8 else 4
            out.append(sq(36 + i * (s + g), 72, s, t["sq"][0], cls=None, r=4))
            out.append(f'<g class="wv" style="animation-delay:{i * 0.05:.2f}s">'
                       + sq(36 + i * (s + g), 72, s, t["sq"][lv], delay=0.3 + i * 0.06, r=4) + '</g>')
        out.append(f'<g class="sl" {d(0.4 + n * 0.06)}>' + sq(36, 116, 11, t["accent"], cls=None, r=2)
                   + text(56, 126, "Everything up-to-date", t, 14, t["muted"]) + '</g>')
        out.append(text(w - 36, 126, f"updated {stamp}", t, 12, t["muted"], anchor="end"))
        return "".join(out)

    write("footer", w, h, "git push origin main: Everything up-to-date", draw)


# ---- README ------------------------------------------------------------------------------
def picture(name: str, width: str, alt: str, url: str | None = None) -> str:
    img = (f'<picture><source media="(prefers-color-scheme: dark)" srcset="./cards/{name}-dark.svg">'
           f'<img src="./cards/{name}-light.svg" width="{width}" alt="{escape(alt)}"></picture>')
    return f'<a href="{escape(url)}">{img}</a>' if url else img


def readme(items: list[dict], has_commits: bool) -> None:
    user = CONFIG["username"]
    gh = f"https://github.com/{user}"
    portfolio = next((l["url"] for l in CONFIG["links"] if l["slug"] == "portfolio"), gh)
    worlds = "".join(picture(f"world-{x['file']}", "32%", f"{x['label']}: {x['blurb']}", portfolio) for x in CONFIG["worlds"])
    rows = [picture(f"project-{k + 1}", "100%", f"{p['name']}: {p['description']}", p["url"]) for k, p in enumerate(items)]
    certs = CONFIG.get("certifications", [])
    cert_block = []
    if certs:
        cert_page = CONFIG.get("certifications_page", portfolio)
        cert_block = [picture("certifications", "100%", "Certifications from Anthropic and OpenAI", cert_page),
                      "<sub>Verify: " + " · ".join(f'<a href="{escape(c["url"])}">{escape(c["name"])}</a>' for c in certs) + "</sub>"]
    link_w = f"{max(15, 96 // len(CONFIG['links']))}%"
    link_row = "".join(picture(f"link-{l['slug']}", link_w, l["label"], l["url"]) for l in CONFIG["links"])
    parts = [
        "<!-- Generated by scripts/render_squares.py from profile.json and live GitHub data. Edit profile.json, not this file. -->",
        '<div align="center">',
        picture("header", "100%", f'{" ".join(CONFIG["name_lines"]).title()}, {CONFIG["role"]}, {CONFIG["location"]}', portfolio),
        picture("about", "100%", "git log: about me"),
        *([picture("experience", "100%", "Experience timeline", portfolio)] if CONFIG.get("experience") else []),
        *([picture("ai", "100%", "AI in my work")] if CONFIG.get("ai") else []),
        *cert_block,
        *([picture("commits", "100%", "Latest commits", f"{gh}?tab=repositories")] if has_commits else []),
        picture("stack", "100%", "Stack: " + ", ".join(n for n, _ in CONFIG["stack"])),
        picture("stats", "49%", "GitHub stats") + picture("languages", "49%", "Languages"),
        picture("streak", "100%", "Contribution graph and streaks"),
        picture("months", "100%", "Contributions month by month"),
        worlds,
        picture("building", "100%", "What I’m building", f"{gh}?tab=repositories"),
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
    items = project_list(stats)
    for old in [*OUT.glob("project-*.svg"), *OUT.glob("commits-*.svg")]:  # these cards come and go with the data
        old.unlink()
    header(stats, sample, days)
    about()
    experience_card()
    ai_card()
    certifications_card()
    has_commits = commits_card(stats)
    stack()
    stats_card(stats, sample)
    languages_card(stats, sample)
    streak_card(days)
    months_card(days)
    world_tiles(stats, sample)
    projects(items, stats)
    links()
    footer(stats)
    readme(items, has_commits)


if __name__ == "__main__":
    main()
