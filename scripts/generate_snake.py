#!/usr/bin/env python3
"""Generate a realistic animated snake SVG eating the contribution graph.

Unlike the default blocky snake, this renders:
- a smooth Catmull-Rom spline route over the 53x7 contribution grid
  (serpentine Hamiltonian path visiting every cell),
- the snake as tapered body segments that follow the spline with
  arc-length pacing (SMIL animateMotion), head with eyes + flicking
  forked tongue,
- contribution days as glowing berries (radius/colour by level)
  that disappear when the head reaches them, then reset each loop.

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
STEP = 22
SIZE = 16
DUR = 14.0  # seconds per loop
SEGMENTS = 22

THEMES = {
    "light": {
        "empty": "#e6e9f0",
        "berry": ["#fb7185", "#f43f5e", "#e11d48", "#be123c"],
        "body": [(2, 132, 199), (147, 51, 234), (225, 29, 72)],
        "head": "#0284c7",
    },
    "dark": {
        "empty": "rgba(255,255,255,0.07)",
        "berry": ["#fb7185", "#f43f5e", "#fb7185", "#fda4af"],
        "berry_hi": "#fecdd3",
        "body": [(56, 189, 248), (192, 132, 252), (251, 113, 133)],
        "head": "#38bdf8",
    },
}


def fetch_contributions(token, user):
    """Return a 53x7 grid of contribution counts (weeks x days, Sunday first)."""
    since = (datetime.now(timezone.utc) - timedelta(days=364)).isoformat().replace("+00:00", "Z")
    query = """
    query($login: String!, $since: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $since) {
          contributionCalendar {
            weeks {
              contributionDays { contributionCount }
            }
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
    for x, week in enumerate(weeks[:WEEKS]):
        for y, day in enumerate(week["contributionDays"][:DAYS]):
            grid[x][y] = int(day.get("contributionCount", 0))
    return grid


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


def serpentine_points():
    """Hamiltonian path over the grid: down column 0, up column 1, ..."""
    pts = []
    for x in range(WEEKS):
        ys = range(DAYS) if x % 2 == 0 else range(DAYS - 1, -1, -1)
        for y in ys:
            pts.append((x, y))
    return pts


def center(x, y):
    return (STEP / 2 + x * STEP, STEP / 2 + y * STEP)


def catmull_rom_path(points):
    """Smooth SVG path (cubic beziers) through points [(x,y), ...]."""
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


def lerp_color(a, b, t):
    return tuple(round(a[i] + (b[i] - a[i]) * t) for i in range(3))


def body_color(theme, frac):
    c1, c2, c3 = theme["body"]
    if frac < 0.5:
        return lerp_color(c1, c2, frac * 2)
    return lerp_color(c2, c3, (frac - 0.5) * 2)


def esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def build_svg(grid, theme_name):
    theme = THEMES[theme_name]
    width = WEEKS * STEP
    height = DAYS * STEP
    route_pts = [center(x, y) for x, y in serpentine_points()]
    total_cells = len(route_pts)
    route_d = catmull_rom_path(route_pts)

    parts = []
    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" '
        f'aria-label="Snake eating the GitHub contribution graph">'
    )
    parts.append("<defs>")
    parts.append(f'<path id="route" d="{route_d}" fill="none" stroke="none"/>')
    # Soft glow for berries (dark theme) via a radial gradient sprite.
    parts.append(
        '<radialGradient id="berryGlow"><stop offset="0%" stop-color="#ffffff" stop-opacity="0.85"/>'
        '<stop offset="45%" stop-color="#ffffff" stop-opacity="0.25"/>'
        '<stop offset="100%" stop-color="#ffffff" stop-opacity="0"/></radialGradient>'
    )
    parts.append("</defs>")

    # Background cells (faint rounded squares, GitHub-style)
    for x in range(WEEKS):
        for y in range(DAYS):
            cx, cy = center(x, y)
            parts.append(
                f'<rect x="{cx - SIZE/2:.1f}" y="{cy - SIZE/2:.1f}" width="{SIZE}" height="{SIZE}" '
                f'rx="4" fill="{theme["empty"]}"/>'
            )

    # Berries: contribution days as glowing fruit, eaten when head arrives.
    for idx, (x, y) in enumerate(serpentine_points()):
        count = grid[x][y]
        lvl = level_of(count)
        if lvl == 0:
            continue
        cx, cy = center(x, y)
        r = 3.4 + lvl * 1.05
        eat = idx / max(total_cells - 1, 1)
        eat = min(max(eat, 0.001), 0.995)
        color = theme["berry"][lvl - 1]
        kt1 = eat
        kt2 = min(eat + 0.004, 0.998)
        parts.append(
            f'<g><circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r + 2.4:.1f}" fill="url(#berryGlow)" opacity="0.5"/>'
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="{color}"/>'
            f'<circle cx="{cx - r * 0.35:.1f}" cy="{cy - r * 0.35:.1f}" r="{max(r * 0.32, 0.9):.1f}" fill="rgba(255,255,255,0.75)"/>'
            f'<animate attributeName="opacity" values="1;1;0;0;1" '
            f'keyTimes="0;{kt1:.5f};{kt2:.5f};0.999;1" dur="{DUR}s" '
            f'repeatCount="indefinite"/></g>'
        )

    # Snake body: tapered segments trailing the head along the spline.
    seg_spacing_sec = DUR * (1.15 / max(total_cells - 1, 1))
    for i in range(SEGMENTS):
        frac = i / max(SEGMENTS - 1, 1)
        color = body_color(theme, frac)
        r = 9.6 - frac * 7.0
        delay = seg_spacing_sec * (i + 1)
        parts.append(
            f'<circle r="{r:.1f}" fill="rgb({color[0]},{color[1]},{color[2]})">'
            f'<animateMotion dur="{DUR}s" begin="{delay:.3f}s" repeatCount="indefinite" rotate="auto">'
            f'<mpath href="#route"/></animateMotion></circle>'
        )

    # Head: rounded skull, eyes looking forward, flicking forked tongue.
    parts.append(
        '<g>'
        f'<path d="M 9 0 L 17 0 M 17 0 L 20.5 -2.6 M 17 0 L 20.5 2.6" stroke="#fb7185" '
        'stroke-width="1.7" fill="none" stroke-linecap="round">'
        '<animate attributeName="opacity" values="0;1;0;1;0;0" keyTimes="0;0.06;0.12;0.5;0.56;1" '
        f'dur="{DUR}s" repeatCount="indefinite"/></path>'
        f'<circle r="10" fill="{theme["head"]}"/>'
        '<circle cx="4.6" cy="-3.6" r="3.1" fill="#ffffff"/>'
        '<circle cx="4.6" cy="3.6" r="3.1" fill="#ffffff"/>'
        '<circle cx="5.8" cy="-3.6" r="1.7" fill="#0b0e14"/>'
        '<circle cx="5.8" cy="3.6" r="1.7" fill="#0b0e14"/>'
        '<circle cx="6.4" cy="-4.2" r="0.6" fill="#ffffff"/>'
        '<circle cx="6.4" cy="3.0" r="0.6" fill="#ffffff"/>'
        f'<animateMotion dur="{DUR}s" begin="0s" repeatCount="indefinite" rotate="auto">'
        '<mpath href="#route"/></animateMotion>'
        '</g>'
    )

    parts.append("</svg>")
    return "\n".join(parts)


def main():
    token = os.environ.get("GH_TOKEN", "")
    user = os.environ.get("GH_USER", "")
    if not token or not user:
        raise SystemExit("Set GH_TOKEN and GH_USER environment variables.")
    grid = fetch_contributions(token, user)
    total = sum(sum(row) for row in grid)
    print(f"contributions fetched for {user}: {total} in last year")

    out_dir = Path("dist")
    out_dir.mkdir(parents=True, exist_ok=True)
    for theme_name, filename in (("light", "snake.svg"), ("dark", "snake-dark.svg")):
        svg = build_svg(grid, theme_name)
        (out_dir / filename).write_text(svg, encoding="utf-8")
        print(f"wrote {out_dir / filename} ({len(svg) // 1024} KB)")


if __name__ == "__main__":
    main()
