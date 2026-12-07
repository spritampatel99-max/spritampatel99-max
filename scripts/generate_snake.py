#!/usr/bin/env python3
"""Generate a realistic animated snake SVG eating the contribution graph.

Design (matching the reference realistic snake):
- Green gradient elliptical body segments with dorsal highlights and
  diamond markings, tapering tail -> thick mid-body -> neck.
- Sculpted head with yellow slit-pupil eyes, nostrils, and a flicking
  forked tongue (CSS animation), plus a soft drop shadow.
- Contribution cells are GitHub-green tiles that pop when the head
  arrives (per-cell CSS keyframes), on a rounded card with a footer
  label ("@user • N active contribution days hunted") + Less/More legend.
- The snake travels a smooth Catmull-Rom spline over the 53x7 grid,
  entering from off-screen left and exiting right, 36s loop.

Data: GitHub GraphQL contributionsCollection for the repo owner.
Run:  GH_TOKEN=... GH_USER=<owner> python scripts/generate_snake.py
Out:  dist/snake.svg (light) and dist/snake-dark.svg (dark)
"""
import json
import math
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

WEEKS = 53
DAYS = 7
CELL = 13
STEP = 17
ORIGIN_X = 28
ORIGIN_Y = 26
WIDTH = 953
HEIGHT = 207
DUR = 36.0
SEGMENTS = 38
SEG_PITCH_PX = 12.0

THEMES = {
    "dark": {
        "bg": "#0d1117", "bg_stroke": "#30363d",
        "cells": ["#161b22", "#0e4429", "#006d32", "#26a641", "#39d353"],
        "cell_inner": "rgba(255,255,255,0.22)",
        "cell_inner_empty": "rgba(255,255,255,0.05)",
        "body_grad": [("#56d364", "0%"), ("#1f7a31", "55%"), ("#092610", "100%")],
        "head_grad": [("#4ae168", "0%"), ("#238636", "60%"), ("#0c2d13", "100%")],
        "highlight": "#b4f8c0",
        "diamond": "#071f0d",
        "label": "#8b949e",
    },
    "light": {
        "bg": "#ffffff", "bg_stroke": "#d0d7de",
        "cells": ["#ebedf0", "#9be9a8", "#40c463", "#30a14e", "#216e39"],
        "cell_inner": "rgba(255,255,255,0.5)",
        "cell_inner_empty": "rgba(0,0,0,0.04)",
        "body_grad": [("#4ade80", "0%"), ("#16a34a", "55%"), ("#14532d", "100%")],
        "head_grad": [("#22c55e", "0%"), ("#15803d", "60%"), ("#052e16", "100%")],
        "highlight": "#bbf7d0",
        "diamond": "#052e16",
        "label": "#57606a",
    },
}


def fetch_contributions(token, user):
    """Return (grid, active_days): grid[x][y] counts, Sunday-first rows."""
    since = (datetime.now(timezone.utc) - timedelta(days=364)).isoformat().replace("+00:00", "Z")
    query = """
    query($login: String!, $since: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $since) {
          contributionCalendar {
            weeks { contributionDays { contributionCount } }
          }
        }
      }
    }"""
    body = json.dumps({"query": query, "variables": {"login": user, "since": since}}).encode()
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=body,
        method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = json.loads(resp.read().decode())
    weeks = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]["weeks"]
    grid = [[0] * DAYS for _ in range(WEEKS)]
    active = 0
    for x, week in enumerate(weeks[:WEEKS]):
        for y, day in enumerate(week["contributionDays"][:DAYS]):
            c = int(day.get("contributionCount", 0))
            grid[x][y] = c
            if c > 0:
                active += 1
    return grid, active


def level_of(count):
    if count <= 0:
        return 0
    if count <= 2:
        return 1
    if count <= 5:
        return 2
    if count <= 9:
        return 3
    return 4


def cell_center(x, y):
    return (ORIGIN_X + x * STEP + CELL / 2, ORIGIN_Y + y * STEP + CELL / 2)


def serpentine_route():
    """Entry off-screen left -> serpentine through every cell -> exit right."""
    pts = [(-40.0, cell_center(0, 3)[1])]
    for x in range(WEEKS):
        ys = range(DAYS) if x % 2 == 0 else range(DAYS - 1, -1, -1)
        for y in ys:
            pts.append(cell_center(x, y))
    pts.append((WIDTH + 45.0, cell_center(WEEKS - 1, 3)[1] + 0.4))
    return pts


def catmull_rom_path(points):
    if len(points) < 2:
        return ""
    d = [f"M {points[0][0]:.1f} {points[0][1]:.1f}"]
    for i in range(len(points) - 1):
        p0 = points[i - 1] if i > 0 else points[i]
        p1, p2 = points[i], points[i + 1]
        p3 = points[i + 2] if i + 2 < len(points) else p2
        c1 = (p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6)
        c2 = (p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6)
        d.append(f"C {c1[0]:.1f} {c1[1]:.1f}, {c2[0]:.1f} {c2[1]:.1f}, {p2[0]:.1f} {p2[1]:.1f}")
    return " ".join(d)


def cumulative_lengths(points):
    cum = [0.0]
    for i in range(1, len(points)):
        dx = points[i][0] - points[i - 1][0]
        dy = points[i][1] - points[i - 1][1]
        cum.append(cum[-1] + math.hypot(dx, dy))
    return cum


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def seg_rx(frac):
    """Tail grows to a thick mid-body, then tapers slightly into the neck."""
    if frac < 0.68:
        return 1.5 + (7.6 - 1.5) * (frac / 0.68) ** 0.8
    return 7.6 - (7.6 - 6.1) * ((frac - 0.68) / 0.32)


def build_svg(grid, active_days, user, theme_name):
    theme = THEMES[theme_name]
    route_pts = serpentine_route()
    cum = cumulative_lengths(route_pts)
    total_len = cum[-1] or 1.0
    route_d = catmull_rom_path(route_pts)
    # Cell (x,y) is route point index 1 + serpentine index; map via order list.
    order = []
    for x in range(WEEKS):
        ys = range(DAYS) if x % 2 == 0 else range(DAYS - 1, -1, -1)
        for y in ys:
            order.append((x, y))
    eat_frac = {}
    for idx, (x, y) in enumerate(order):
        eat_frac[(x, y)] = cum[idx + 1] / total_len

    parts = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" '
        f'width="{WIDTH}" height="{HEIGHT}" role="img" aria-label="Realistic Contribution Snake">'
    )
    parts.append("<defs>")
    parts.append(f'<path id="snake-path" d="{route_d}" fill="none" />')
    stops = "".join(
        f'<stop offset="{off}" stop-color="{col}" />' for col, off in theme["body_grad"]
    )
    parts.append(
        f'<radialGradient id="body-grad" cx="35%" cy="28%" r="72%">{stops}</radialGradient>'
    )
    stops_h = "".join(
        f'<stop offset="{off}" stop-color="{col}" />' for col, off in theme["head_grad"]
    )
    parts.append(
        f'<linearGradient id="head-grad" x1="0%" y1="0%" x2="100%" y2="100%">{stops_h}</linearGradient>'
    )
    parts.append(
        '<filter id="snake-shadow" x="-40%" y="-40%" width="180%" height="180%">'
        '<feDropShadow dx="0" dy="2.5" stdDeviation="2.2" flood-color="#000000" flood-opacity="0.52" />'
        '</filter>'
    )
    parts.append(
        '<filter id="tile-glow" x="-30%" y="-30%" width="160%" height="160%">'
        '<feDropShadow dx="0" dy="0" stdDeviation="2.2" flood-color="#39d353" flood-opacity="0.38" />'
        '</filter>'
    )
    parts.append("</defs>")

    # CSS: tongue flick + per-cell eat keyframes
    css = []
    css.append(".bg-card { fill: " + theme["bg"] + "; }")
    css.append(
        ".label-text { font: 600 11px -apple-system, BlinkMacSystemFont, 'Segoe UI', "
        f"Helvetica, Arial, sans-serif; fill: {theme['label']}; }}"
    )
    css.append(
        "@keyframes flick { 0% { transform: scaleX(0.55); opacity: 0.75; } "
        "100% { transform: scaleX(1.18); opacity: 1; } }"
    )
    css.append(
        ".tongue { animation: flick 0.38s ease-in-out infinite alternate; transform-origin: 11px 0px; }"
    )
    cell_class = {}
    for n, (x, y) in enumerate(order):
        if level_of(grid[x][y]) == 0:
            continue
        cls = f"c{n}"
        cell_class[(x, y)] = cls
        eat = eat_frac[(x, y)] * 100
        start = max(eat - 0.6, 0.0)
        big = eat
        gone = min(eat + 0.8, 98.5)
        cx, cy = cell_center(x, y)
        css.append(
            f"@keyframes eat-{n} {{ 0%, {start:.2f}% {{ opacity: 1; transform: scale(1); }} "
            f"{big:.2f}% {{ opacity: 1; transform: scale(1.25); }} "
            f"{gone:.2f}%, 98.5% {{ opacity: 0.12; transform: scale(0.82); }} "
            f"100% {{ opacity: 1; transform: scale(1); }} }}"
        )
        css.append(
            f".{cls} {{ transform-origin: {cx:.1f}px {cy:.1f}px; "
            f"animation: eat-{n} {DUR}s linear infinite; }}"
        )
    parts.append("<style>" + "".join(css) + "</style>")

    # Card background
    parts.append(
        f'<rect class="bg-card" x="0" y="0" width="{WIDTH}" height="{HEIGHT}" rx="10" '
        f'stroke="{theme["bg_stroke"]}" stroke-width="1" />'
    )

    # Grid tiles
    parts.append('<g id="grid">')
    for x in range(WEEKS):
        for y in range(DAYS):
            lvl = level_of(grid[x][y])
            fill = theme["cells"][lvl]
            cls = cell_class.get((x, y))
            cls_attr = f' class="{cls}"' if cls else ""
            filt = ' filter="url(#tile-glow)"' if lvl == 4 else ""
            inner_opacity = theme["cell_inner"] if lvl > 0 else theme["cell_inner_empty"]
            tx, ty = ORIGIN_X + x * STEP, ORIGIN_Y + y * STEP
            parts.append(
                f'<g{cls_attr}{filt}><rect x="{tx}" y="{ty}" width="{CELL}" height="{CELL}" rx="3" fill="{fill}" />'
                f'<rect x="{tx + 0.8}" y="{ty + 0.8}" width="{CELL - 1.6}" height="{CELL - 1.6}" rx="2.4" '
                f'fill="none" stroke="{inner_opacity}" stroke-width="0.7" /></g>'
            )
    parts.append("</g>")

    # Snake body: elliptical tapered segments with highlight + diamond marks.
    spacing_sec = DUR * (SEG_PITCH_PX / total_len)
    parts.append('<g id="snake" filter="url(#snake-shadow)">')
    for i in range(SEGMENTS):
        frac = i / max(SEGMENTS - 1, 1)
        rx = seg_rx(frac)
        ry = rx * 0.84
        begin = -spacing_sec * i
        seg = [f'<ellipse cx="0" cy="0" rx="{rx:.2f}" ry="{ry:.2f}" fill="url(#body-grad)" />']
        seg.append(
            f'<ellipse cx="0" cy="{-ry * 0.35:.2f}" rx="{rx * 0.72:.2f}" ry="{ry * 0.24:.2f}" '
            f'fill="{theme["highlight"]}" opacity="0.32" />'
        )
        if i % 2 == 1 and i > 2:
            seg.append(
                f'<path d="M {-rx * 0.42:.2f} 0 L 0 {-ry * 0.62:.2f} L {rx * 0.42:.2f} 0 L 0 {ry * 0.62:.2f} Z" '
                f'fill="{theme["diamond"]}" opacity="0.42" />'
            )
        seg.append(
            f'<animateMotion dur="{DUR}s" begin="{begin:.3f}s" repeatCount="indefinite" rotate="auto">'
            '<mpath href="#snake-path" /></animateMotion>'
        )
        parts.append("<g>" + "".join(seg) + "</g>")

    # Head: sculpted shape, yellow slit-pupil eyes, flicking forked tongue.
    head_begin = -spacing_sec * SEGMENTS
    parts.append(
        '<g filter="url(#snake-shadow)">'
        '<path class="tongue" d="M 11 0 L 20 0 L 25.5 -3.1 M 20 0 L 25.5 3.1" stroke="#ff3b5c" '
        'stroke-width="1.6" stroke-linecap="round" fill="none" />'
        '<path d="M -11 -8.1 C -4.5 -11.4, 4.5 -8.5, 12.7 -3.1 C 14.8 -1.2, 14.8 1.2, 12.7 3.1 '
        'C 4.5 8.5, -4.5 11.4, -11 8.1 C -14 5.0, -14 -5.0, -11 -8.1 Z" '
        'fill="url(#head-grad)" stroke="#0c2d13" stroke-width="0.7" />'
        f'<path d="M -5.8 -6.2 Q 2.6 -5.2, 9.1 -1.9" stroke="{theme["highlight"]}" stroke-width="1.3" '
        'stroke-linecap="round" fill="none" opacity="0.5" />'
        f'<path d="M -5.8 6.2 Q 2.6 5.2, 9.1 1.9" stroke="{theme["highlight"]}" stroke-width="1.3" '
        'stroke-linecap="round" fill="none" opacity="0.5" />'
        f'<path d="M -3.9 0 L 4.5 -2.6 L 7.1 0 L 4.5 2.6 Z" fill="{theme["diamond"]}" opacity="0.35" />'
        '<circle cx="10.4" cy="-1.8" r="0.8" fill="#071f0d" />'
        '<circle cx="10.4" cy="1.8" r="0.8" fill="#071f0d" />'
        '<ellipse cx="2.3" cy="-5.5" rx="2.9" ry="2.0" fill="#ffca28" />'
        '<ellipse cx="2.3" cy="5.5" rx="2.9" ry="2.0" fill="#ffca28" />'
        '<ellipse cx="2.8" cy="-5.5" rx="0.7" ry="1.7" fill="#080b09" />'
        '<ellipse cx="2.8" cy="5.5" rx="0.7" ry="1.7" fill="#080b09" />'
        '<circle cx="3.3" cy="-6.0" r="0.6" fill="#ffffff" opacity="0.92" />'
        '<circle cx="3.3" cy="5.0" r="0.6" fill="#ffffff" opacity="0.92" />'
        f'<animateMotion dur="{DUR}s" begin="{head_begin:.3f}s" repeatCount="indefinite" rotate="auto">'
        '<mpath href="#snake-path" /></animateMotion>'
        '</g>'
    )
    parts.append("</g>")

    # Footer label + Less/More legend
    parts.append(
        f'<text x="28" y="189" class="label-text">@{esc(user)} • {active_days} active contribution days hunted</text>'
    )
    parts.append(f'<text x="768" y="189" class="label-text">Less</text>')
    lx = 798
    for i, color in enumerate(theme["cells"]):
        parts.append(
            f'<rect x="{lx + i * 14}" y="180" width="10" height="10" rx="2" fill="{color}" />'
        )
    parts.append(f'<text x="874" y="189" class="label-text">More</text>')

    parts.append("</svg>")
    return "\n".join(parts)


def main():
    token = os.environ.get("GH_TOKEN", "")
    user = os.environ.get("GH_USER", "")
    if not token or not user:
        raise SystemExit("Set GH_TOKEN and GH_USER environment variables.")
    grid, active = fetch_contributions(token, user)
    total_contrib = sum(sum(row) for row in grid)
    print(f"contributions for {user}: {total_contrib} over {active} active days")

    out_dir = Path("dist")
    out_dir.mkdir(parents=True, exist_ok=True)
    for theme_name, filename in (("light", "snake.svg"), ("dark", "snake-dark.svg")):
        svg = build_svg(grid, active, user, theme_name)
        (out_dir / filename).write_text(svg, encoding="utf-8")
        print(f"wrote {out_dir / filename} ({len(svg) // 1024} KB)")


if __name__ == "__main__":
    main()
