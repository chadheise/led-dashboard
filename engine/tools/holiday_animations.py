"""Animated New Year's icons, plus the original fireworks artwork.

Each animation is a function of loop position ``p`` (0 <= p < 1) returning a
complete SVG document, so every loop closes seamlessly by construction. Most
re-pose the parts of a committed Twemoji source; the fireworks and the
rotating mirror ball are drawn from scratch. ``bake_icons.py`` rasterizes the
frames into horizontal sprite strips.
"""

from __future__ import annotations

import math
import random
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path

TWEMOJI_DIR = Path(__file__).parent / "icon_sources" / "twemoji"
FPS = 12  # keep in sync with libraries/holidays/library.py::_ANIMATION_FPS
TAU = 2 * math.pi


def _parts(name: str) -> list[str]:
    """The source SVG's top-level shapes, serialized individually in z-order."""
    root = ET.parse(TWEMOJI_DIR / f"{name}.svg").getroot()
    return [ET.tostring(el, encoding="unicode") for el in root]


def _svg(body: str, view: str = "0 0 36 36") -> str:
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{view}">{body}</svg>'


def _g(body: str, transform: str = "", opacity: float = 1.0) -> str:
    return f'<g transform="{transform}" opacity="{opacity:.3f}">{body}</g>'


def _circle(x: float, y: float, r: float, fill: str, opacity: float = 1.0) -> str:
    return f'<circle cx="{x:.2f}" cy="{y:.2f}" r="{r:.2f}" fill="{fill}" opacity="{opacity:.3f}"/>'


def _line(x1: float, y1: float, x2: float, y2: float, color: str, width: float, opacity: float = 1.0) -> str:
    return (
        f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" stroke="{color}" '
        f'stroke-width="{width:.2f}" stroke-linecap="round" opacity="{opacity:.3f}"/>'
    )


def _ramp(x: float, start: float, end: float) -> float:
    """0 before `start`, 1 after `end`, linear between."""
    return max(0.0, min(1.0, (x - start) / (end - start)))


def _ease_out(u: float) -> float:
    return 1 - (1 - u) ** 3


# -- Fireworks ----------------------------------------------------------------

# (center x, center y, radius, outer color, inner color, spokes, launch phase)
_SHELLS = [
    (14.0, 14.0, 14.5, "#FF2E4C", "#FFC83A", 14, 0.00),
    (25.5, 10.5, 11.0, "#2F9BFF", "#B8F0FF", 12, 0.34),
    (21.0, 18.0, 13.5, "#FFB81F", "#FFF0A0", 14, 0.67),
]
# The still composes a big shell with two smaller ones clear of it.
_STILL_SHELLS = [
    (13.0, 13.0, 14.0, "#FF2E4C", "#FFC83A", 10, 0.52),
    (28.5, 8.0, 8.5, "#2F9BFF", "#B8F0FF", 8, 0.45),
    (25.5, 25.5, 10.0, "#3DDC5A", "#F4FF9A", 8, 0.5),
]


def _burst(x: float, y: float, radius: float, outer: str, inner: str, spokes: int, age: float) -> str:
    """One shell exploding; `age` runs 0 (ignition) to 1 (burnt out).

    Every spark drags a trail along the curved path it has flown, which is
    what separates a firework from a plain starburst at LED resolution.
    """

    def spark(angle: float, reach: float, at: float) -> tuple[float, float]:
        r = reach * _ease_out(min(1.0, at * 1.25))
        return x + math.cos(angle) * r, y + math.sin(angle) * r + 7.0 * at * at * radius / 14

    fade = 1 - _ramp(age, 0.65, 1.0)
    steps = 7
    oldest = age * (0.12 + 0.55 * _ramp(age, 0.35, 1.0))  # trails burn out from the center
    out = []
    for i in range(spokes):
        angle = TAU * (i + 0.5) / spokes
        reach = radius * (1.0 if i % 2 == 0 else 0.72)
        pts = [spark(angle, reach, oldest + (age - oldest) * k / steps) for k in range(steps + 1)]
        for k in range(steps):
            u = (k + 1) / steps
            out.append(_line(*pts[k], *pts[k + 1], inner if u < 0.3 else outer, 1.0 + 0.8 * u, fade * (0.65 + 0.35 * u)))
        out.append(_circle(*pts[-1], 1.15, inner, fade))
    flash = 1 - _ramp(age, 0.0, 0.25)
    if flash > 0:
        out.append(_circle(x, y, 2.8 * flash, "#FFFFFF"))
    return "".join(out)


def fireworks_still() -> str:
    return _svg("".join(_burst(*shell) for shell in _STILL_SHELLS))


def fireworks(p: float) -> str:
    rise, life = 0.16, 0.6  # fractions of the loop
    out = []
    for x, y, r, outer, inner, n, launch in _SHELLS:
        q = (p - launch) % 1.0
        if q < rise:
            head = 36 + (y - 36) * _ease_out(q / rise)
            out.append(_line(x, min(36.0, head + 6), x, head, outer, 1.2, 0.7))
            out.append(_circle(x, head, 1.1, "#FFF3B8"))
        elif q < rise + life:
            out.append(_burst(x, y, r, outer, inner, n, (q - rise) / life))
    return _svg("".join(out))


# -- Clinking glasses ---------------------------------------------------------


def clinking_glasses(p: float) -> str:
    parts = _parts("clinking_glasses")  # sparks, then glass/wine/6 bubbles twice
    # Swing together, touch at p=0.4 with a small rebound, then drift apart.
    apart = 1 - _ramp(p, 0.15, 0.4) ** 2
    if p > 0.4:
        apart = 0.25 * math.sin(math.pi * _ramp(p, 0.4, 0.55)) + (1 - math.cos(math.pi * _ramp(p, 0.7, 1.0))) / 2
    angle = 8 * apart

    def bubbles(xs: list[float]) -> str:
        out = []
        for i, x in enumerate(xs):
            u = (i * 0.37 + p) % 1.0
            out.append(_circle(x, 19.5 - 12 * u, 0.75, "#FFF0C0", min(1.0, 5 * u, 5 * (1 - u))))
        return "".join(out)

    left = parts[1] + parts[2] + bubbles([8.6, 11.6, 9.8, 7.8, 10.8])
    right = parts[9] + parts[10] + bubbles([23.4, 20.4, 22.2, 24.2, 21.2])
    out = [_g(left, f"rotate({-angle:.3f} 6 34)"), _g(right, f"rotate({angle:.3f} 26 35.5)")]
    s = _ramp(p, 0.4, 0.62)
    if 0 < s < 1:
        for deg in (-150, -120, -90, -60, -30):
            a = math.radians(deg)
            r0, r1 = 1.5 + 4 * s, 3.0 + 4 * _ease_out(s)
            cx, cy = 16.0, 1.5
            out.append(_line(cx + math.cos(a) * r0, cy + math.sin(a) * r0,
                             cx + math.cos(a) * r1, cy + math.sin(a) * r1, "#FF8A3E", 1.5, 1 - s * s))
    return _svg("".join(out), "-4.5 -6 42 42")


# -- Champagne bottle ---------------------------------------------------------


def champagne_bottle(p: float) -> str:
    parts = _parts("champagne_bottle")  # 0-3 foam, 4-5 cork, 6+ bottle
    pop = 0.3
    shake = math.sin(p / pop * TAU * 3) * 2.5 * (p / pop) if p < pop else 0.0
    recoil = 1.5 * (1 - _ramp(p, pop, pop + 0.15)) if p >= pop else 0.0
    q = _ramp(p, pop, 1.0)

    spray = []
    if p >= pop:
        rng = random.Random(7)
        for _ in range(26):
            born, speed = rng.uniform(0, 0.55), rng.uniform(9, 17)
            a = math.radians(225 + rng.uniform(-24, 24))
            size, shade = rng.uniform(0.7, 1.5), rng.choice(["#FFFFFF", "#E4EBEF", "#FFE8B6"])
            u = (q - born) / 0.45
            if 0 < u < 1:
                x = 8 + math.cos(a) * speed * u
                y = 8 + math.sin(a) * speed * u + 13 * u * u
                spray.append(_circle(x, y, size, shade, 1 - u**3))
        foam = _ease_out(_ramp(q, 0.0, 0.3))
        spray.append(_g("".join(parts[0:4]), f"translate(7.5 9) scale({foam:.3f}) translate(-7.5 -9)",
                        1 - _ramp(q, 0.75, 1.0)))
    # Seated the cork sits 4 units down the neck; popped it leaves the frame.
    off = 4 - 32 * _ramp(p, pop, pop + 0.2)
    cork = _g("".join(parts[4:6]), f"translate({off:.2f} {off:.2f})")
    if p > 0.93:  # a fresh cork settles back in as the loop restarts
        cork = _g("".join(parts[4:6]), "translate(4 4)", _ramp(p, 0.93, 1.0))
    bottle = _g(cork + "".join(parts[6:]), f"translate({recoil:.2f} {recoil:.2f}) rotate({shake:.2f} 28 28)")
    return _svg(bottle + "".join(spray), "-5 -5 41 41")


# -- Mirror ball --------------------------------------------------------------


def mirror_ball(p: float) -> str:
    cx, cy, radius = 17.5, 18.0, 14.8
    bands, columns, period = 8, 20, 4  # the tile pattern repeats every `period` columns
    palette = ["#ADE3FF", "#F0FFFF", "#7CC4FF", "#CCB3FF", "#B0F7FF", "#F1C6FF"]
    rng = random.Random(3)
    tiles = [[rng.choice(palette) for _ in range(period)] for _ in range(bands)]

    def point(lat: float, lon: float) -> str:
        return f"{cx + radius * math.cos(lat) * math.sin(lon):.2f},{cy + radius * math.sin(lat):.2f}"

    out = [_circle(cx, cy, 15.5, "#2F8FE8")]
    for b in range(bands):
        lat0 = -math.pi / 2 + math.pi * (b + 0.08) / bands
        lat1 = -math.pi / 2 + math.pi * (b + 0.92) / bands
        for c in range(columns):
            lon0 = TAU * (c + 0.07 + p * period) / columns
            mid = (lon0 + TAU * 0.43 / columns + math.pi) % TAU - math.pi
            if abs(mid) >= math.pi / 2:
                continue
            lon0 = max(-math.pi / 2, mid - TAU * 0.43 / columns)
            lon1 = min(math.pi / 2, mid + TAU * 0.43 / columns)
            # Tiles flare white as they sweep past the light at upper left.
            glint = abs(mid + 0.6) < 0.2 and b in (2, 3)
            fill = "#FFFFFF" if glint else tiles[b][c % period]
            pts = " ".join([point(lat0, lon0), point(lat0, lon1), point(lat1, lon1), point(lat1, lon0)])
            out.append(f'<polygon points="{pts}" fill="{fill}" opacity="{0.55 + 0.45 * math.cos(mid):.3f}"/>')
    for i, (x, y, size, color) in enumerate(
        [(32.5, 3.5, 4.2, "#E3CCFF"), (32.5, 31.5, 4.2, "#B0F7FF"), (3.0, 5.5, 3.6, "#7CC4FF"), (12.0, 11.0, 4.5, "#FFFFFF")]
    ):
        s = size * (0.25 + 0.75 * (0.5 + 0.5 * math.sin(TAU * (p + i * 0.27))))
        k = s * 0.22
        out.append(
            f'<path fill="{color}" d="M{x} {y - s:.2f}L{x + k:.2f} {y - k:.2f}L{x + s:.2f} {y}L{x + k:.2f} {y + k:.2f}'
            f'L{x} {y + s:.2f}L{x - k:.2f} {y + k:.2f}L{x - s:.2f} {y}L{x - k:.2f} {y - k:.2f}Z"/>'
        )
    return _svg("".join(out))


# -- Partying face ------------------------------------------------------------


def partying_face(p: float) -> str:
    parts = _parts("partying_face")  # 0-3 face, 4-5 hat, 6-10 blower, 11+ confetti
    puff = 0.5 - 0.5 * math.cos(TAU * p * 2)  # two toots per loop
    stretch = 0.5 + 0.5 * puff
    blower = _g("".join(parts[6:11]), f"translate(17 26.5) scale({stretch:.3f} 1) translate(-17 -26.5)")
    head = _g("".join(parts[0:6]) + blower, f"rotate({4 * math.sin(TAU * p):.2f} 17 34)")
    rng = random.Random(11)
    confetti = []
    colors = ["#55ACEE", "#EA596E", "#77B255", "#FFD24D", "#AA8DD8"]
    for i in range(12):
        # Half fall in the clear right-hand strip, the rest anywhere behind the face.
        x = rng.uniform(26, 37) if i % 2 else rng.uniform(-1, 37)
        y = -3 + 42 * ((i * 0.31 + p) % 1.0)
        x += 1.2 * math.sin(TAU * (p + i * 0.2))
        spin = 360 * p + i * 50
        confetti.append(_g(f'<rect x="-1.2" y="-0.8" width="2.4" height="1.6" fill="{colors[i % 5]}"/>',
                           f"translate({x:.2f} {y:.2f}) rotate({spin:.1f})"))
    return _svg("".join(confetti) + head, "-1 -1 38 38")


# -- Party popper -------------------------------------------------------------


def party_hat(p: float) -> str:
    parts = _parts("party_hat")  # 0-2 cone, 3-6 streamers, 7+ dots (last is on the cone)
    pop = 0.2
    squeeze = 1 - 0.1 * math.sin(math.pi * _ramp(p, 0.0, pop))
    kick = 1 + 0.08 * math.sin(math.pi * _ramp(p, pop, pop + 0.15))
    cone = _g("".join(parts[0:3]) + parts[-1], f"translate(0 36) scale({squeeze * kick:.3f}) translate(0 -36)")
    burst = ""
    if p > pop:
        q = _ramp(p, pop, 1.0)
        spread = 0.1 + 0.9 * _ease_out(_ramp(q, 0.0, 0.4))
        burst = _g("".join(parts[3:-1]),
                   f"translate(0 {5 * _ramp(q, 0.35, 1.0) ** 2:.2f}) translate(18 18) scale({spread:.3f}) translate(-18 -18)",
                   1 - _ramp(q, 0.7, 1.0))
    return _svg(cone + burst)


# icon id -> (frame function, loop length in seconds)
ANIMATIONS: dict[str, tuple[Callable[[float], str], float]] = {
    "clinking_glasses_animated": (clinking_glasses, 2.0),
    "champagne_bottle_animated": (champagne_bottle, 2.5),
    "fireworks_animated": (fireworks, 3.0),
    "mirror_ball_animated": (mirror_ball, 2.0),
    "partying_face_animated": (partying_face, 2.0),
    "party_hat_animated": (party_hat, 2.0),
}
