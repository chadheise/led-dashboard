"""Animated holiday icons.

Each animation is a function of loop position ``p`` (0 <= p < 1) returning a
complete SVG document, so every loop closes seamlessly by construction. Most
re-pose the parts of a committed Twemoji source; the ones whose parts can't move
that way, or that Twemoji lacks (fireworks, mirror ball, rainbow, flags, paper fan,
sleigh, snowflakes, balloons, Lincoln, cross, carnival mask, maypole, poppy, Eiffel
Tower, menorah) are drawn from scratch. ``bake_icons.py`` rasterizes the frames into
horizontal sprite strips.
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


# -- Shared helpers for the other holidays ------------------------------------


def _wave(p: float, cycles: int = 1, phase: float = 0.0) -> float:
    """A sine that completes whole `cycles` per loop, so it always closes."""
    return math.sin(TAU * (cycles * p + phase))


def _poly(pts: list[tuple[float, float]], fill: str, opacity: float = 1.0) -> str:
    joined = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    return f'<polygon points="{joined}" fill="{fill}" opacity="{opacity:.3f}"/>'


def _polyline(pts: list[tuple[float, float]], color: str, width: float, opacity: float = 1.0) -> str:
    joined = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
    return (
        f'<polyline points="{joined}" fill="none" stroke="{color}" stroke-width="{width:.2f}" '
        f'stroke-linecap="round" stroke-linejoin="round" opacity="{opacity:.3f}"/>'
    )


def _ellipse(x: float, y: float, rx: float, ry: float, fill: str, opacity: float = 1.0) -> str:
    return f'<ellipse cx="{x:.2f}" cy="{y:.2f}" rx="{rx:.2f}" ry="{ry:.2f}" fill="{fill}" opacity="{opacity:.3f}"/>'


def _scale_about(x: float, y: float, sx: float, sy: float | None = None) -> str:
    return f"translate({x} {y}) scale({sx:.3f} {sx if sy is None else sy:.3f}) translate({-x} {-y})"


def _mix(a: str, b: str, u: float) -> str:
    """Blend two #RRGGBB colors."""
    ca, cb = (tuple(int(c[i : i + 2], 16) for i in (1, 3, 5)) for c in (a, b))
    return "#%02x%02x%02x" % tuple(round(x + (y - x) * u) for x, y in zip(ca, cb))


def _sparkle(x: float, y: float, size: float, color: str, pinch: float = 0.22) -> str:
    """A four-pointed twinkle."""
    k = size * pinch
    return _poly([(x, y - size), (x + k, y - k), (x + size, y), (x + k, y + k),
                  (x, y + size), (x - k, y + k), (x - size, y), (x - k, y - k)], color)


def _snow(p: float, count: int, seed: int) -> str:
    rng = random.Random(seed)
    out = []
    for i in range(count):
        x = rng.uniform(1, 35) + 1.0 * _wave(p, 1, i * 0.3)
        out.append(_circle(x, -2 + 40 * ((i * 0.618 + p) % 1.0), rng.uniform(0.6, 0.95), "#FFFFFF"))
    return "".join(out)


# -- Valentine's Day ----------------------------------------------------------


def heart(p: float) -> str:
    beat = max(math.exp(-(((p - c) / 0.07) ** 2)) * a for c, a in ((0.2, 1.0), (0.42, 0.7)))
    return _svg(_g("".join(_parts("heart")), _scale_about(18, 19, 0.82 + 0.18 * beat)))


def cupid_arrow(p: float) -> str:
    parts = _parts("cupid_arrow")  # bow, string, arrowhead, 7 feathers, shaft
    arrow = parts[2] + "".join(parts[3:10]) + parts[10]
    # Hold at full draw, loose at 0.25, then nock and draw the next arrow.
    loose, nocked, drawn = 0.25, 0.6, 0.92
    if p < loose:
        nock, shift, alpha = 30.0, 0.25 * _wave(p, 16), 1.0
    elif p < nocked:
        nock = 17 + 4 * math.exp(-14 * (p - loose)) * math.cos(60 * (p - loose))
        shift, alpha = -300 * (p - loose), 1.0
    else:
        pull = 1 - (1 - _ramp(p, nocked + 0.05, drawn)) ** 2
        nock, shift, alpha = 17 + 13 * pull, -13 * (1 - pull), _ramp(p, nocked, nocked + 0.06)
    string = _polyline([(29.8, 4.0), (nock, nock), (4.0, 29.8)], "#D99E82", 1.0)
    out = string + parts[0] + _g(arrow, f"translate({shift:.2f} {shift:.2f})", alpha)
    q = _ramp(p, loose + 0.04, nocked)
    if 0 < q < 1:  # a heart left hanging where the arrow went
        size = 0.38 * _ease_out(min(1.0, q * 2))
        out += _g("".join(_parts("heart")), f"translate(17 {17 - 4 * q:.2f}) scale({size:.3f}) translate(-18 -18)",
                  1 - _ramp(q, 0.7, 1.0))
    return _svg(out)


# -- St. Patrick's Day --------------------------------------------------------


def shamrock(p: float) -> str:
    leaf = _g("".join(_parts("shamrock")), f"rotate({9 * _wave(p):.2f} 20 35) " + _scale_about(18, 35, 0.86))
    glints = ""
    for i, (x, y) in enumerate(((17, 7), (7, 21), (28, 14))):
        u = (p + i / 3) % 1.0
        if u < 0.35:
            glints += _sparkle(x, y, 5.0 * math.sin(math.pi * u / 0.35), "#FFF3A0")
    return _svg(leaf + glints)


def rainbow(p: float) -> str:
    colors = ["#EB2027", "#F19020", "#FFCB4C", "#5C903F", "#2B7FC0", "#8767AC"]

    def arc(r: float, u0: float, u1: float, color: str, width: float, opacity: float = 1.0) -> str:
        pts = []
        for k in range(25):
            a = math.pi / 2 * (u0 + (u1 - u0) * k / 24)
            pts.append((36 - r * math.cos(a), 36 - r * math.sin(a)))
        joined = " ".join(f"{x:.2f},{y:.2f}" for x, y in pts)
        return (f'<polyline points="{joined}" fill="none" stroke="{color}" stroke-width="{width}" '
                f'opacity="{opacity:.3f}"/>')

    out = []
    for i, color in enumerate(colors):
        # Bands paint in one after another, then drain away the same way.
        start = 1 - (1 - _ramp(p, 0.72 + i * 0.02, 0.88 + i * 0.02)) ** 2
        end = _ease_out(_ramp(p, 0.02 + i * 0.03, 0.27 + i * 0.03))
        if end > start:
            out.append(arc(34.5 - 3 * i, start, end, color, 3.1))
    shine = _ramp(p, 0.42, 0.7)
    if 0 < shine < 1:
        out.append(arc(27, max(0.0, shine - 0.07), min(1.0, shine + 0.07), "#FFFFFF", 18, 0.45))
    return _svg("".join(out))


# -- Easter -------------------------------------------------------------------


def egg(p: float) -> str:
    shell = "".join(_parts("egg"))
    zigzag = [(4, 18), (8, 15), (11.5, 19), (15, 15), (18.5, 19), (22, 15), (25.5, 19), (29, 15), (32, 18)]
    edge = " ".join(f"{x},{y}" for x, y in zigzag)
    clips = (
        f'<defs><clipPath id="top"><polygon points="0,-5 36,-5 {" ".join(reversed(edge.split()))}"/></clipPath>'
        f'<clipPath id="bottom"><polygon points="{edge} 36,40 0,40"/></clipPath></defs>'
    )
    # Rock harder and harder, crack, pop open on a chick, then close up again.
    rocking = _ramp(p, 0.0, 0.3) * (1 - _ramp(p, 0.36, 0.42))
    tilt = 9 * rocking * math.sin(TAU * p * 8)
    lift = _ease_out(_ramp(p, 0.42, 0.52)) * (1 - _ramp(p, 0.88, 0.98) ** 2)
    blink = 0.15 if 0.68 < p < 0.72 else 1.0
    chick_y = 19 - 5.5 * lift
    chick = (
        _circle(18, chick_y, 8.6, "#FFD93B")
        + _ellipse(14.6, chick_y - 1.5, 1.3, 1.6 * blink, "#292F33")
        + _ellipse(21.4, chick_y - 1.5, 1.3, 1.6 * blink, "#292F33")
        + _poly([(15.8, chick_y + 0.8), (20.2, chick_y + 0.8), (18, chick_y + 4)], "#F4900C")
    )
    top = f'<g transform="translate(0 {-9.5 * lift:.2f}) rotate({14 * lift:.2f} 18 10)"><g clip-path="url(#top)">{shell}</g></g>'
    bottom = f'<g clip-path="url(#bottom)">{shell}</g>'
    crack = _polyline(zigzag[1:-1], "#A8705C", 0.8, _ramp(p, 0.2, 0.36) * (1 - _ramp(p, 0.93, 1.0)))
    body = (chick if lift > 0 else "") + top + bottom + (crack if lift < 0.05 else "")
    return _svg(clips + _g(body, f"rotate({tilt:.2f} 18 35)"), "-4 -7 43 43")


def bunny(p: float) -> str:
    parts = _parts("bunny")  # head+ears, inner ears, muzzle, teeth, 2 eyes, nose
    hop = max(0.0, math.sin(TAU * p * 2)) if p < 0.5 else 0.0
    squash = 1 - 0.09 * max(0.0, -math.sin(TAU * p * 2)) if p < 0.5 else 1.0
    lid = 0.12 if 0.62 < p < 0.68 else 1.0
    twitch = 1 + 0.22 * _wave(p, 6) if p > 0.7 else 1.0
    eyes = _g(parts[4] + parts[5], _scale_about(18, 24.4, 1, lid))
    nose = _g(parts[6], _scale_about(18, 25, twitch))
    body = _g("".join(parts[0:4]) + eyes + nose, _scale_about(18, 36, 0.88 * (2 - squash), 0.88 * squash))
    return _svg(_g(body, f"translate(0 {-4.2 * hop:.2f}) rotate({3 * _wave(p):.2f} 18 36)"))


# -- Independence Day ---------------------------------------------------------


# (u, v) -> point, and (u0, u1, v0, v1, color[, opacity]) -> shape
_ClothAt = Callable[[float, float], tuple[float, float]]
_ClothBand = Callable[..., str]


def _rippling_flag(p: float, design: Callable[[_ClothAt, _ClothBand], list[str]]) -> str:
    left, width, top, height = 1.0, 34.0, 6.0, 24.0

    def at(u: float, v: float) -> tuple[float, float]:
        """Flag coordinates (0..1, 0..1) to the rippling cloth; hoist edge is calm."""
        return left + width * u, top + height * v + 2.6 * min(1.0, 0.25 + u) * math.sin(TAU * (1.25 * u - p))

    def band(u0: float, u1: float, v0: float, v1: float, color: str, opacity: float = 1.0) -> str:
        n = 16
        us = [u0 + (u1 - u0) * k / n for k in range(n + 1)]
        return _poly([at(u, v0) for u in us] + [at(u, v1) for u in reversed(us)], color, opacity)

    out = design(at, band)
    # Light and shadow travel with the folds.
    n = 24
    for k in range(n):
        slope = math.cos(TAU * (1.25 * (k + 0.5) / n - p))
        out.append(band(k / n, (k + 1) / n, 0, 1, "#000000" if slope > 0 else "#FFFFFF", (0.38 if slope > 0 else 0.15) * abs(slope)))
    return _svg("".join(out))


def flag(p: float) -> str:
    def design(at: _ClothAt, band: _ClothBand) -> list[str]:
        out = [band(0, 1, 0, 1, "#C8253A")]
        out += [band(0, 1, i / 13, (i + 1) / 13, "#F2F2F2") for i in range(1, 13, 2)]
        out.append(band(0, 0.46, 0, 7 / 13, "#3B4FA8"))
        for row in range(4):
            for col in range(4 if row % 2 == 0 else 3):
                x, y = at(0.07 + 0.105 * col + (0.052 if row % 2 else 0), 0.075 + 0.128 * row)
                out.append(_circle(x, y, 0.8, "#FFFFFF"))
        return out

    return _rippling_flag(p, design)


def french_flag(p: float) -> str:
    return _rippling_flag(p, lambda at, band: [
        band(0, 1 / 3, 0, 1, "#2148C0"), band(1 / 3, 2 / 3, 0, 1, "#F2F2F2"), band(2 / 3, 1, 0, 1, "#E0283C")])


def juneteenth_flag(p: float) -> str:
    def design(at: _ClothAt, band: _ClothBand) -> list[str]:
        def star(points: int, outer: float, inner: float, color: str) -> str:
            pts = []
            for k in range(2 * points):
                a, r = math.pi * k / points, inner if k % 2 else outer
                # The flag is wider than it is tall: even the burst out.
                pts.append(at(0.5 + r * math.sin(a) * 24 / 34, 0.5 - r * math.cos(a)))
            return _poly(pts, color)

        horizon = [at(k / 24, 0.72 - 0.3 * math.sin(math.pi * k / 24)) for k in range(25)]
        return [band(0, 1, 0, 1, "#2148C0"), _poly([*horizon, at(1, 1), at(0.5, 1), at(0, 1)], "#E0283C"),
                star(12, 0.44, 0.33, "#FFFFFF"), star(12, 0.35, 0.25, "#E0283C"), star(5, 0.27, 0.11, "#FFFFFF")]

    return _rippling_flag(p, design)


# -- Halloween ----------------------------------------------------------------


def pumpkin(p: float) -> str:
    parts = _parts("pumpkin")  # body, stem, carved face
    flicker = 0.62 + 0.2 * _wave(p, 2) + 0.13 * _wave(p, 5, 0.3) + 0.08 * _wave(p, 9, 0.1)
    flicker = max(0.0, min(1.0, flicker))
    # The dark rim keeps the carving legible when candlelight nears the skin color.
    lit = _mix("#FFB414", "#FFFBC8", flicker)
    face = parts[2].replace('fill="#642116"', f'fill="{lit}" stroke="#642116" stroke-width="1.3"')
    body = parts[0].replace("#F4900C", _mix("#D96A05", "#F78A12", flicker))
    return _svg(_g(body + parts[1] + face, f"rotate({3 * _wave(p):.2f} 18 36)"))


def ghost(p: float) -> str:
    parts = _parts("ghost")  # body, left eye, right eye, right pupil, mouth
    pupil = _g(parts[3], f"translate({1.3 * _wave(p, 1, 0.1):.2f} {1.0 * _wave(p, 2):.2f})")
    mouth = _g(parts[4], _scale_about(19.5, 23, 0.86 + 0.16 * _wave(p, 2)))
    body = _g(parts[0] + parts[1] + parts[2] + pupil + mouth,
              f"translate({1.4 * _wave(p):.2f} {2.4 * _wave(p, 2, 0.25):.2f}) rotate({6 * _wave(p, 1, 0.2):.2f} 18 18)")
    return _svg(body, "-3 -3 42 42")


# -- Diwali -------------------------------------------------------------------


def oil_lamp(p: float) -> str:
    parts = _parts("oil_lamp")  # bowl, rim, oil, wick, flame, flame core, oil highlight
    tall = 1 + 0.09 * _wave(p, 2) + 0.07 * _wave(p, 5, 0.2)
    lean = 7 * _wave(p, 1) + 4 * _wave(p, 3, 0.4)
    flame = _g(parts[4], f"translate(31 17.8) skewX({lean:.2f}) scale({2 - tall:.3f} {tall:.3f}) translate(-31 -17.8)")
    core = _g(parts[5], f"translate(31 17.8) skewX({lean * 0.7:.2f}) scale(1 {0.9 * tall:.3f}) translate(-31 -17.8)")
    halo = _circle(31, 11, 9.5 + 0.8 * _wave(p, 5, 0.2), "#FF9A1F", 0.16) + _circle(31, 12, 6.8, "#FFB347", 0.18)
    shimmer = _g(parts[6], _scale_about(12, 22.8, 0.9 + 0.2 * _wave(p, 2)), 0.75 + 0.25 * _wave(p, 3))
    return _svg(halo + "".join(parts[0:3]) + shimmer + parts[3] + flame + core, "0 -1.5 37.5 37.5")


def string_lights(p: float) -> str:
    big = _g(_parts("string_lights")[0], _scale_about(21.1, 18, 0.66 + 0.34 * _wave(p, 1, 0.25)))
    out = [big]
    for i, (x, y) in enumerate(((5.9, 7.2), (10.2, 29.0))):
        out.append(_sparkle(x, y, 3.4 + 2.2 * _wave(p, 1, 0.6 + 0.3 * i), "#FFE07A", 0.32))
    return _svg("".join(out))


# -- Thanksgiving -------------------------------------------------------------


def turkey(p: float) -> str:
    parts = _parts("turkey")  # feet, wattle, beak, head+neck, body, eye, feathers
    strut = _wave(p, 2)
    wattle = _g(parts[1], f"rotate({16 * _wave(p, 2, 0.15):.2f} 5.5 6)")
    head = _g(wattle + parts[2] + parts[3] + parts[5], f"translate({-0.6 + 1.6 * strut:.2f} {0.7 * abs(strut):.2f}) rotate({5 * strut:.2f} 9 20)")
    tail = _g(parts[6], f"rotate({4 * _wave(p, 4):.2f} 20 20)" if p > 0.5 else "")
    return _svg(parts[0] + _g(head + parts[4] + tail, f"rotate({2.5 * _wave(p):.2f} 17 32)"), "-2.5 -1.5 39 39")


def pie(p: float) -> str:
    out = ["".join(_parts("pie"))]
    for i, x0 in enumerate((9.0, 17.0, 25.0)):
        base = (4.0, 6.0, 10.0)[i]
        pts = []
        for k in range(13):
            u = k / 12
            pts.append((x0 + 1.9 * math.sin(TAU * (0.9 * u - p + i * 0.3)) * (0.4 + 0.6 * u), base - 3 - 12 * u))
        for k in range(12):  # wisps thin out as they rise
            u = (k + 0.5) / 12
            puff = 0.75 + 0.25 * math.sin(TAU * (u - 2 * p + i * 0.37))
            out.append(_line(*pts[k], *pts[k + 1], "#E8F1F8", 1.8 - 0.7 * u, puff * (1 - u)))
    return _svg("".join(out), "-4.5 -12 45 45")


# -- Lunar New Year -----------------------------------------------------------


def lantern(p: float) -> str:
    parts = _parts("lantern")  # caps, body, stripes
    glow = 0.5 + 0.35 * _wave(p, 2) + 0.15 * _wave(p, 5, 0.3)
    body = parts[1].replace("#BE1931", _mix("#A81028", "#E8402A", glow))
    stripes = parts[2].replace("#DD2E44", _mix("#DD2E44", "#FF9A3C", glow))
    caps = parts[0].replace("#292F33", "#D9A23A")  # gilt: near-black vanishes on the panel
    light = _ellipse(18, 18, 8, 9, "#FFE27A", 0.3 * glow) + _ellipse(18, 18, 4.5, 6, "#FFF6C0", 0.4 * glow)
    return _svg(_g(caps + body + stripes + light, f"rotate({9 * _wave(p):.2f} 18 -4) " + _scale_about(18, 2, 0.9)), "-2.5 -1.5 41 41")


def paper_fan(p: float) -> str:
    cx, cy = 18.0, 28.0
    # Snap open, flutter while held, fold away.
    opened = _ease_out(_ramp(p, 0.05, 0.3)) * (1 - _ramp(p, 0.82, 0.98) ** 2)
    half = math.radians(5 + 59 * opened)
    turn = math.radians(8 * opened * math.sin(TAU * 3 * _ramp(p, 0.3, 0.82)))
    folds = 8

    def at(r: float, u: float) -> tuple[float, float]:
        a = -math.pi / 2 + turn + half * (2 * u - 1)
        return cx + r * math.cos(a), cy + r * math.sin(a)

    out = []
    for i in range(folds):
        u0, um, u1 = i / folds, (i + 0.5) / folds, (i + 1) / folds
        out.append(_poly([at(7, u0), at(19, u0), at(19.6, um), at(7, um)], "#FF1F56"))
        out.append(_poly([at(7, um), at(19.6, um), at(19, u1), at(7, u1)], "#B8002E"))
        out.append(_poly([at(14.4, u0), at(15.8, u0), at(15.8, u1), at(14.4, u1)], "#FFC83A"))
    out += [_line(cx, cy, *at(7.6, i / folds), "#DE9A7E", 0.9) for i in range(folds + 1)]
    out += [_line(cx, cy, *at(18.6, u), "#DE9A7E", 1.1) for u in (0.0, 1.0)]
    out.append(_circle(cx, cy, 1.4, "#FFC83A"))
    return _svg("".join(out), "-1.5 -1 39 39")


# -- Christmas ----------------------------------------------------------------


def tree(p: float) -> str:
    parts = _parts("tree")  # trunk, 9 bough layers, 6 ornaments, star
    ornaments = [(16.5, 12, 1.5, "#FFCC4D"), (20, 25, 2, "#FFCC4D"), (22.5, 15.5, 2.5, "#DD2E44"),
                 (10, 26, 2, "#DD2E44"), (14, 19, 2, "#4DB8FF"), (26, 23, 2, "#4DB8FF")]
    out = ["".join(parts[0:10])]
    for i, (x, y, r, color) in enumerate(ornaments):
        lit = 0.5 + 0.5 * _wave(p, 2, i / 3)
        out.append(_circle(x, y, r + 1.4, color, 0.35 * lit))
        out.append(_circle(x, y, r, _mix(_mix("#000000", color, 0.55), _mix(color, "#FFFFFF", 0.2), lit)))
    star = parts[16].replace("#FFAC33", _mix("#FFAC33", "#FFF6B0", 0.5 + 0.5 * _wave(p, 2)))
    out.append(_g(star, _scale_about(18.5, 3.6, 1 + 0.15 * _wave(p, 2))))
    return _svg("".join(out), "0 -0.5 36.5 36.5")


def santa_hat(p: float) -> str:
    # 0-1 ear+face, 2 hat, 3 ear, 4 eyes, 5 nose, 6 beard, 7 mouth, 8-9 hair, 10 pompom, 11 brim
    parts = _parts("santa_hat")
    laugh = abs(math.sin(TAU * p * 3)) if p < 0.5 else 0.0  # ho, ho, ho
    wink = 1 - 0.88 * math.sin(math.pi * _ramp(p, 0.62, 0.82))
    eyes = _ellipse(10, 19, 1.1, 2, "#662113") + _ellipse(20, 19, 1.1, 2 * wink, "#662113")
    mouth = _ellipse(15, 29 + 0.5 * laugh, 4.2, 1 + 1.2 * laugh, _mix("#FFDC5D", "#8A1F1F", min(1.0, 2 * laugh)))
    beard = _g(parts[6], f"translate(0 {0.6 * laugh:.2f})")
    pompom = _g(parts[10], f"rotate({9 * _wave(p, 2):.2f} 31 12)")
    head = parts[0] + parts[1] + parts[2] + parts[3] + eyes + parts[5] + beard + mouth + parts[8] + parts[9] + pompom + parts[11]
    return _svg(_g(head, f"translate(0 {-0.9 * laugh:.2f}) rotate({3 * _wave(p):.2f} 16 34)"), "-2 -2.5 42 42")


def _reindeer(stride: float, nose: str) -> str:
    """A galloping reindeer facing right, centered on its body; `stride` is 0..1."""
    far, near = "#8A5230", "#C07F4C"
    legs = []
    for hip, phase, color in ((-2.4, 0.5, far), (3.0, 0.15, far), (-3.0, 0.4, near), (2.4, 0.0, near)):
        a = 0.75 * math.sin(TAU * (stride + phase))
        knee = (hip + 2.2 * math.sin(a), 1.0 + 2.2 * math.cos(a))
        b = a - 0.5 * (1 + math.cos(TAU * (stride + phase)))
        legs.append(_polyline([(hip, 1.0), knee, (knee[0] + 2.0 * math.sin(b), knee[1] + 2.0 * math.cos(b))], color, 1.1))
    antlers = "".join(_polyline(pts, "#8A5A2B", 0.8) for pts in (
        [(5.6, -5.2), (4.9, -7.4), (3.4, -8.6)], [(5.0, -7.2), (6.2, -9.0)], [(5.3, -6.3), (3.4, -6.4)]))
    return (
        "".join(legs[:2]) + antlers + _circle(-4.2, -1.0, 0.8, "#FFFFFF")
        + _ellipse(0, 0, 4.2, 2.0, near) + "".join(legs[2:])
        + _poly([(1.8, -1.2), (4.9, -5.0), (6.4, -4.0), (4.0, 1.0)], near)
        + _ellipse(6.6, -4.5, 1.8, 1.15, near) + _circle(6.5, -4.9, 0.4, "#2A1A10")
        + _line(3.0, -2.6, 4.7, -0.9, "#E8203A", 0.9) + _circle(8.3, -4.2, 0.95, nose)
    )


def _sleigh() -> str:
    """Santa in his sleigh, facing right."""
    return (
        _circle(-3.4, -3.4, 2.8, "#3E9B45") + _circle(-3.4, -6.2, 0.9, "#FFC83A")  # sack
        + _ellipse(1.0, -1.8, 2.5, 2.8, "#E8203A") + _circle(1.4, -5.0, 1.8, "#FFD3A6")
        + _ellipse(1.9, -3.8, 1.7, 1.5, "#FFFFFF")
        + _poly([(-0.6, -6.0), (3.2, -6.2), (1.0, -8.6), (-1.6, -8.4)], "#E8203A")
        + _line(-0.4, -6.0, 3.0, -6.2, "#FFFFFF", 1.0) + _circle(-1.7, -8.0, 0.9, "#FFFFFF")
        + '<path fill="#C4122F" d="M-7-4.4Q-7.2 2.6-3 2.6H3.6Q7 2.4 7-2.6 5.4.2 3.4-.2H-1Q-3.4-.6-4.2-4.4Z"/>'
        + _polyline([(-7.0, -4.4), (-4.2, -4.4), (-3.2, -1.2), (-1.0, -0.2), (3.4, -0.2), (5.6, -0.6), (7.0, -2.6)], "#FFC83A", 0.8)
        + _line(-3.5, 2.6, -3.5, 4.4, "#FFC83A", 0.8) + _line(3.0, 2.6, 3.0, 4.4, "#FFC83A", 0.8)
        + _polyline([(-6.4, 4.4), (5.0, 4.4), (7.2, 3.6), (7.8, 1.8)], "#FFC83A", 1.0)
        + _line(2.2, -2.2, 4.6, -2.6, "#E8203A", 1.3) + _circle(4.8, -2.6, 0.7, "#FFFFFF")
    )


def _sleigh_team(x: float, scale: float, path: Callable[[float], float], stride: float, trail: float | None) -> str:
    """Two reindeer pulling the sleigh along `path`, with the leader at `x`."""
    spots = [x, x - 13 * scale, x - 29 * scale]
    placed = []
    for sx in spots:
        slope = math.degrees(math.atan2(path(sx + 1) - path(sx - 1), 2))
        placed.append(f"translate({sx:.2f} {path(sx):.2f}) rotate({slope:.2f}) scale({scale})")
    out = []
    if trail is not None:  # stardust shed behind the runners
        for i in range(9):
            back = 8 + 2.0 * i
            sx = spots[2] - back * scale
            size = (1.9 - 0.13 * i) * (0.55 + 0.45 * math.sin(TAU * (6 * trail + i * 0.37)))
            out.append(_sparkle(sx, path(sx) + 2.5 * math.sin(i * 2.4), size, "#FFE07A", 0.35))
    rein = [(x + 3.5 * scale, path(x + 3.5 * scale) - 1.6 * scale), (spots[1] + 3.5 * scale, path(spots[1] + 3.5 * scale) - 1.6 * scale),
            (spots[2] + 4.8 * scale, path(spots[2] + 4.8 * scale) - 2.6 * scale)]
    out.append(_polyline(rein, "#E8203A", 0.6))
    out.append(_g(_sleigh(), placed[2]))
    out.append(_g(_reindeer(stride + 0.35, "#2A1A10"), placed[1]))
    out.append(_g(_reindeer(stride, "#FF2A2A"), placed[0]))
    return "".join(out)


def _moonlit_sky(p: float) -> str:
    out = [_circle(18, 17, 15.5, "#F7E9B0")]
    out += [_circle(x, y, r, "#E6D28C") for x, y, r in ((12, 10, 2.6), (24, 8, 1.7), (26, 22, 3.0), (13, 25, 2.0), (18, 15, 1.3))]
    for i, (x, y) in enumerate(((2.5, 4), (33.5, 3), (3, 32), (33, 31.5))):
        out.append(_sparkle(x, y, 1.5 + 0.8 * _wave(p, 2, i * 0.3), "#FFFFFF", 0.3))
    return "".join(out)


def santa_sleigh(p: float) -> str:
    # The team is longer than the icon, so it flies through: Rudolph first, Santa last.
    x = -10 + 94 * p

    def path(sx: float) -> float:
        return 28 - 9 * math.sin(math.pi * max(-0.2, min(1.2, sx / 36))) + 0.5 * _wave(p, 4)

    return _svg(_moonlit_sky(p) + _sleigh_team(x, 1.0, path, 8 * p, p))


def _snowflake(x: float, y: float, r: float, turn: float, color: str) -> str:
    out = []
    for arm in range(6):
        a = math.radians(60 * arm + turn)
        ca, sa = math.cos(a), math.sin(a)
        out.append(_line(x, y, x + r * ca, y + r * sa, color, 0.5 + 0.17 * r))
        if r > 3:  # barbs only where the panel can resolve them
            for side in (-1, 1):
                b = a + side * math.pi / 4
                bx, by = x + 0.55 * r * ca, y + 0.55 * r * sa
                out.append(_line(bx, by, bx + 0.36 * r * math.cos(b), by + 0.36 * r * math.sin(b), color, 0.4 + 0.13 * r))
    return "".join(out)


def snowfall(p: float) -> str:
    out = [_snow(p, 14, 21)]
    # (x, start height, radius, 60-degree turns per loop, color); a flake looks
    # identical every 60 degrees, so whole turns close the loop.
    flakes = [(9, 0.18, 6.8, 1, "#FFFFFF"), (27, 0.62, 6.2, -1, "#BFE6FF"), (28.5, 0.12, 4.2, 1, "#FFFFFF"),
              (7, 0.72, 4.4, -1, "#8CD0FF"), (18, 0.42, 3.8, 1, "#BFE6FF")]
    for i, (x, start, r, turns, color) in enumerate(flakes):
        y = -8 + 52 * ((start + p) % 1.0)
        out.append(_snowflake(x + 1.6 * _wave(p, 1, i * 0.23), y, r, 60 * turns * p + 15 * i, color))
    return _svg("".join(out))


def snowman(p: float) -> str:
    # 0-1 body+head, 2 hat, 3 brim, 4 scarf, 5 buttons, 6 nose, 7 eyes, 8 both arms
    parts = _parts("snowman")
    clips = ('<defs><clipPath id="l"><rect x="-4" y="0" width="22" height="36"/></clipPath>'
             '<clipPath id="r"><rect x="18" y="0" width="22" height="36"/></clipPath></defs>')
    tip = math.sin(math.pi * _ramp(p, 0.55, 0.95))  # wave hello, then tip the hat
    greet = 16 * math.sin(TAU * 3 * _ramp(p, 0.0, 0.5))
    hat = _g(parts[2] + parts[3] + _line(13.5, 5.2, 22.5, 5.2, "#E8203A", 1.5),
             f"translate({1.5 * tip:.2f} {-2.8 * tip:.2f}) rotate({14 * tip:.2f} 24 7)")
    blink = _g(parts[7], _scale_about(18, 10, 1, 0.15 if 0.5 < p < 0.55 else 1.0))
    left = _g(f'<g clip-path="url(#l)">{parts[8]}</g>', f"rotate({7 * _wave(p, 2):.2f} 10 21)")
    right = _g(f'<g clip-path="url(#r)">{parts[8]}</g>', f"rotate({greet - 14 * tip:.2f} 26 21)")
    head = _g(parts[1] + parts[6] + blink + hat, f"rotate({4 * _wave(p):.2f} 18 17)")
    body = _g(parts[0] + parts[5] + head + parts[4] + left + right, f"rotate({2.5 * _wave(p):.2f} 18 36)")
    ground = _ellipse(18, 37.5, 22, 3.6, "#FFFFFF")
    return _svg(clips + _snow(p, 10, 8) + ground + body, "-3 -6 42 42")


# -- Birthday -----------------------------------------------------------------

_PARTY_COLORS = ["#FF3B5C", "#FFC83A", "#35B8FF", "#4BD964", "#B77BFF", "#FF8A3E"]


def birthday_cake(p: float) -> str:
    # 0-1 plate, 2-5 cake, then (candle, flame) for the right, middle and left candles
    parts = _parts("birthday_cake")
    blow, relight = 0.4, 0.88
    breath = _ramp(p, blow - 0.06, blow) * (1 - _ramp(p, blow + 0.2, blow + 0.26))
    out = ["".join(parts[0:6])]
    lights = []
    # Left to right, the order the breath reaches them: (x, wick y, candle, flame).
    candles = [(10.3, 6.4, parts[10], parts[11]), (18.0, 9.7, parts[8], parts[9]), (25.7, 6.4, parts[6], parts[7])]
    for i, (x, y, candle, flame) in enumerate(candles):
        out.append(candle)
        gone = blow + 0.06 + 0.06 * i
        lit = 1 - _ramp(p, gone, gone + 0.04) + _ramp(p, relight + 0.03 * i, relight + 0.03 * i + 0.05)
        if lit > 0:
            flicker = 1 + 0.1 * _wave(p, 5, i * 0.3) + 0.06 * _wave(p, 9, i * 0.17)
            lean = 6 * _wave(p, 3, i * 0.21) - 30 * breath * (p < gone + 0.04)
            lights.append(_circle(x, y - 2.5, 5.2 * lit, "#FFB347", 0.22))
            lights.append(_g(flame + _ellipse(x, y - 1.6, 0.9, 1.4, "#FFF3B0"),
                             f"translate({x} {y}) skewX({lean:.2f}) scale({1.15 * lit:.3f} {1.25 * lit * flicker:.3f}) translate({-x} {-y})"))
        smoke = _ramp(p, gone + 0.03, relight)
        if 0 < smoke < 1:
            for k in range(7):  # a wavering thread of smoke that thins as it climbs
                u = smoke * 1.5 - k * 0.09
                if 0 < u < 1:
                    drift = 1.6 * math.sin(TAU * (0.9 * u + i * 0.3)) * u + 2.0 * u
                    lights.append(_circle(x + drift, y - 1 - 11 * u, 0.9 + 0.8 * u, "#DCE6EE", 1 - u * u))
    out += lights
    if breath > 0:
        for i, (y, length) in enumerate(((1.0, 8.0), (4.5, 11.0), (8.0, 7.0))):
            head = -4 + 40 * _ramp(p, blow - 0.06 + 0.02 * i, blow + 0.24)
            out.append(_line(head - length, y, head, y, "#BFE6FF", 0.9, 0.75 * breath))
    return _svg("".join(out), "-3 -6 42 42")


def _balloon(x: float, y: float, color: str, tilt: float, tie: tuple[float, float]) -> str:
    """A balloon centered on (x, y), with its string running down to `tie`."""
    a = math.radians(tilt)
    knot = (x - 9.2 * math.sin(a), y + 9.2 * math.cos(a))
    string = []
    for k in range(13):
        u = k / 12
        string.append((knot[0] + (tie[0] - knot[0]) * u + 0.9 * math.sin(TAU * u) * (1 - u), knot[1] + (tie[1] - knot[1]) * u))
    body = (
        _ellipse(0, 0, 6.8, 8.2, color) + _poly([(0, 7.6), (1.7, 9.9), (-1.7, 9.9)], _mix(color, "#000000", 0.2))
        + _g(_ellipse(0, 0, 1.3, 2.4, "#FFFFFF", 0.75), "translate(-2.9 -3.2) rotate(28)")
    )
    return _polyline(string, "#E6ECF2", 0.7) + _g(body, f"translate({x:.2f} {y:.2f}) rotate({tilt:.2f})")


def balloons(p: float) -> str:
    out = []
    for i, (x, y, color, tilt) in enumerate(((8.5, 13.0, "#35A8FF", -12), (27.5, 12.5, "#FFC22E", 12), (18.0, 10.5, "#FF2E4C", 0))):
        sway = _wave(p, 1, i * 0.33)
        out.append(_balloon(x + 1.3 * sway, y + 1.5 * _wave(p, 1, 0.2 + i * 0.37), color, tilt + 5 * sway, (18, 36)))
    return _svg("".join(out), "-1.5 -1.5 39 39")


def present(p: float) -> str:
    parts = _parts("present")  # box, lid, lid shadow, ribbon, bow
    clips = ('<defs><clipPath id="lid"><rect x="0" y="0" width="36" height="15"/></clipPath>'
             '<clipPath id="box"><rect x="0" y="15" width="36" height="21"/></clipPath></defs>')
    # Rattle, burst open, hold while the surprise showers out, then close.
    pop, shut = 0.28, 0.85
    rattle = 4 * _ramp(p, 0.0, pop) * (1 - _ramp(p, pop, pop + 0.04)) * math.sin(TAU * 20 * p)
    lift = _ease_out(_ramp(p, pop, pop + 0.14)) * (1 - _ramp(p, shut, 0.98) ** 2)
    surprise = []
    q = _ramp(p, pop, shut)
    if 0 < q < 1:
        rng = random.Random(5)
        for i in range(22):
            born, a = rng.uniform(0, 0.4), math.radians(-90 + rng.uniform(-48, 30))
            speed, size = rng.uniform(26, 42), rng.uniform(1.3, 1.9)
            u = (q - born) / 0.6
            if 0 < u < 1:
                x, y = 18 + math.cos(a) * speed * u, 15 + math.sin(a) * speed * u + 22 * u * u
                color = _PARTY_COLORS[i % len(_PARTY_COLORS)]
                surprise.append(_sparkle(x, y, 2.2 * size, color, 0.34) if i % 3 == 0 else _circle(x, y, size, color))
    box = parts[0] + f'<g clip-path="url(#box)">{parts[3]}</g>'
    if lift < 0.05:
        box += parts[2]
    lid = _g(parts[1] + f'<g clip-path="url(#lid)">{parts[3]}</g>' + parts[4],
             f"translate({3 * lift:.2f} {-3 * lift:.2f}) rotate({38 * lift:.2f} 34 13)")
    return _svg(clips + _g(box + lid + "".join(surprise), f"rotate({rattle:.2f} 18 35)"), "-4 -11 47 47")


# -- Martin Luther King Jr. Day -----------------------------------------------


def dove(p: float) -> str:
    parts = _parts("dove")  # twig tip, far wing, body with near wing, twig, leaves
    flap = 0.68 + 0.32 * _wave(p, 2)
    far = 0.68 + 0.32 * _wave(p, 2, -0.08)
    # Everything above the back is wing, so squashing it about that line beats it.
    clips = ('<defs><clipPath id="wing"><rect x="0" y="-9" width="40" height="24.3"/></clipPath>'
             '<clipPath id="body"><rect x="0" y="15" width="40" height="30"/></clipPath></defs>')
    bird = parts[2].replace("#CCD6DD", "#F4F8FF")
    body = (
        _g(parts[1], _scale_about(13, 18, 1, far)) + f'<g clip-path="url(#body)">{bird}</g>'
        + _g(f'<g clip-path="url(#wing)">{bird}</g>', _scale_about(18, 15, 1, flap))
        + parts[0] + _g(parts[3] + parts[4], f"rotate({5 * _wave(p, 1):.2f} 6 18)") + _circle(8.6, 17.0, 0.6, "#2A3540")
    )
    return _svg(clips + _g(body.replace("#5C913B", "#58B53A"), f"translate(0 {-1.3 * _wave(p, 2, -0.2):.2f}) rotate({3 * _wave(p):.2f} 18 18)"), "-1 -1 38 38")


# -- Presidents' Day ----------------------------------------------------------


def lincoln(p: float) -> str:
    tip = math.sin(math.pi * _ramp(p, 0.3, 0.8)) ** 0.7 if 0.3 < p < 0.8 else 0.0
    wink = 1 - 0.85 * math.sin(math.pi * _ramp(p, 0.42, 0.68))
    beard, skin, felt = "#70452A", "#F2BE94", "#4A5C86"  # the hat is lifted from black, which the panel can't show
    face = (
        _poly([(8, 38), (10, 33.5), (18, 31), (26, 33.5), (28, 38)], felt)
        + _poly([(15.5, 31), (20.5, 31), (18, 38)], "#F4F4F4")
        + _circle(9.2, 21, 2, skin) + _circle(26.8, 21, 2, skin)
        + _ellipse(18, 23, 9.4, 11.3, beard) + _ellipse(18, 19.8, 7.3, 8.6, skin)
        + _ellipse(18, 29.5, 6.8, 4.2, beard) + _ellipse(18, 26.3, 2.5, 0.8, "#B4533C")
        + _line(12.6, 17.0, 16, 17.4, beard, 1.2) + _line(20, 17.4, 23.4, 17.0, beard, 1.2)
        + _ellipse(14.5, 19.6, 1.1, 1.4, "#2A1A10") + _ellipse(21.5, 19.6, 1.1, 1.4 * wink, "#2A1A10")
        + _ellipse(18, 22.3, 1.2, 1.7, "#DFA077")
    )
    hat = (
        _poly([(10.2, 14), (9.6, -2), (26.4, -2), (25.8, 14)], felt) + _ellipse(18, -2, 8.4, 1.5, "#6C80B0")
        + _poly([(10.2, 13.5), (10, 9.3), (26, 9.3), (25.8, 13.5)], "#D8283C") + _ellipse(18, 14, 13, 1.9, "#5B6E9C")
    )
    hat = _g(hat, f"translate({3 * tip:.2f} {-4.5 * tip:.2f}) rotate({17 * tip:.2f} 28 14)")
    return _svg(_g(face + hat, f"rotate({2.5 * _wave(p):.2f} 18 38)"), "-7 -12.5 50.5 50.5")


# -- April Fools' Day ---------------------------------------------------------


def clown(p: float) -> str:
    # 0-5 and 7-10 hair, 6 face, 11-12 cheeks, 13 mouth, 14-15 eyes, 16 nose
    parts = _parts("clown")
    honk = sum(math.exp(-(((p - c) / 0.05) ** 2)) for c in (0.3, 0.48))
    bounce = 1 + 0.16 * abs(_wave(p, 2))
    hair = _g("".join(parts[3:6] + parts[9:11]), _scale_about(7, 8, bounce)) + _g("".join(parts[0:3] + parts[7:9]), _scale_about(29, 8, bounce))
    hair = hair.replace("#4289C1", "#22A8FF")
    eyes = _g(parts[14], _scale_about(11.5, 11.5, 1, 1 - 0.8 * min(1.0, honk))) + _g(parts[15], _scale_about(25.5, 11.5, 1, 1 + 0.25 * honk))
    nose = _g(parts[16].replace("#BB1A34", _mix("#E01838", "#FF7088", min(1.0, honk))), _scale_about(18.5, 19.5, 1.1 + 0.5 * honk, 1.1 + 0.2 * honk))
    out = [hair, parts[6], parts[11], parts[12], parts[13], eyes, nose]
    return _svg(_g("".join(out), f"rotate({9 * _wave(p):.2f} 18 30)"), "-3.5 -4.5 43 43")


# -- Good Friday --------------------------------------------------------------


def cross(p: float) -> str:
    out = []
    for i in range(12):  # slow shafts of light; the pattern repeats every other ray
        a = TAU * (i + 2 * p) / 12
        reach = 17.5 if i % 2 else 14.0
        out.append(_poly([(18, 13)] + [(18 + reach * math.cos(a + d), 13 + reach * math.sin(a + d)) for d in (-0.1, 0.1)],
                         "#FFC860", 0.5 + 0.12 * _wave(p)))
    glow = 1 + 0.08 * _wave(p)
    out += [_circle(18, 13, 9.5 * glow, "#FFB347", 0.35), _circle(18, 13, 6.5 * glow, "#FFE9A8", 0.5)]
    for x, y, w, h, color in ((15.7, 1.5, 4.6, 31, "#7A4522"), (7.5, 9, 21, 4.6, "#7A4522"), (16.2, 2, 2.2, 30, "#B87440"), (8, 9.5, 20, 1.9, "#B87440")):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{color}"/>')
    out.append(_ellipse(18, 36, 17, 5.5, "#4E8A3C"))
    return _svg("".join(out), "-0.5 -1.5 37 37")


# -- Mardi Gras ---------------------------------------------------------------


def carnival_mask(p: float) -> str:
    purple, green, gold = "#9A35E0", "#12B054", "#FFC22E"
    out = []
    for i, (deg, length, color) in enumerate(
        ((-62, 15, purple), (62, 15, purple), (-40, 18, green), (40, 18, green), (-20, 20, gold), (20, 20, gold), (0, 21, purple))
    ):
        sway = deg + 5 * _wave(p, 1, abs(deg) / 200)
        plume = _ellipse(0, -length * 0.58, 3.1, length * 0.45, color) + _line(0, 0, 0, -length * 0.9, _mix(color, "#FFFFFF", 0.55), 0.7)
        plume += _circle(0, -length * 0.82, 1.3, gold if color != gold else purple)
        out.append(_g(plume, f"translate(18 20) rotate({sway:.2f})"))
    shape = "M1.5 17.5Q9 14.5 18 18.5 27 14.5 34.5 17.5 35.5 29 26.5 30.5 21 31 18 26 15 31 9.5 30.5.5 29 1.5 17.5Z"
    out.append(f'<path d="{shape}" fill="{purple}" stroke="{gold}" stroke-width="1.5" stroke-linejoin="round"/>')
    for side in (-1, 1):
        out.append(_g(_ellipse(0, 0, 4.4, 2.9, gold) + _ellipse(0, 0, 3.3, 1.9, "#140820"), f"translate({18 + 8.2 * side} 23) rotate({12 * side})"))
    out.append(_poly([(18, 16.5), (20.3, 20), (18, 23.5), (15.7, 20)], "#2BE07A"))
    for i, (x, y) in enumerate(((18, 20), (4.5, 20), (31.5, 20))):
        size = 3.2 * max(0.0, _wave(p, 1, -i / 3))
        if size > 0.2:
            out.append(_sparkle(x, y, size, "#FFFFFF"))
    return _svg(_g("".join(out), f"rotate({3.5 * _wave(p):.2f} 18 30)"), "-3 -4.5 42 42")


# -- May Day ------------------------------------------------------------------


def maypole(p: float) -> str:
    colors = ["#FF3B6B", "#FFC83A", "#35B8FF", "#C07BFF"]
    top = (18.0, 5.0)
    front, back = [], []
    for i in range(8):
        # Half a turn per loop carries each ribbon to one of the same color.
        a = TAU * (i / 8 + p / 2)
        x, y = 18 + 14.5 * math.cos(a), 28 + 4.5 * math.sin(a)
        color = colors[i % 4]
        skip = 1.2 * abs(math.sin(TAU * (2 * p + i / 2 / 2)))
        ribbon = [(top[0] + (x - top[0]) * u, top[1] + (y - 2 - top[1]) * u + 2.2 * math.sin(math.pi * u)) for u in (k / 8 for k in range(9))]
        dancer = _polyline(ribbon, color, 1.5) + _poly([(x, y - 2 - skip), (x + 2.2, y + 3.5 - skip), (x - 2.2, y + 3.5 - skip)], color)
        dancer += _circle(x, y - 2.6 - skip, 1.5, "#F6CFA8" if i % 2 else "#A86C44")
        (front if math.sin(a) > 0 else back).append((y, dancer))
    pole = _line(18, 4, 18, 31, "#F2F2F2", 1.9)
    pole += "".join(_line(17.2, y + 1.5, 18.8, y, "#FF3B6B", 0.9) for y in range(8, 30, 4))
    crown = "".join(_circle(18 + 3.4 * math.cos(TAU * k / 6), 5 + 1.6 * math.sin(TAU * k / 6), 1.5, ("#FF7FB0", "#FFE066", "#FFFFFF")[k % 3]) for k in range(6))
    crown += _circle(18, 3.2, 1.7, "#FFC83A")
    layers = [_ellipse(18, 31, 17.5, 5.5, "#3E9B45")] + [d for _, d in sorted(back)] + [pole] + [d for _, d in sorted(front)] + [crown]
    return _svg("".join(layers), "0 0.8 36 36")


# -- Cinco de Mayo ------------------------------------------------------------


def maracas(p: float) -> str:
    parts = _parts("maracas")  # unused clips, 1-6 right maraca, 7-12 left maraca
    def shake(phase: float) -> float:
        return 11 * _wave(p, 3, phase) * (0.65 + 0.35 * _wave(p))
    right = _g("".join(parts[1:7]), f"rotate({shake(0.25):.2f} 21 34)")
    left = _g("".join(parts[7:13]), f"rotate({-shake(0.0):.2f} 14 31)")
    notes = []
    for i, (x, color) in enumerate(((18, "#35B8FF"), (3.5, "#FF7FB0"), (33, "#FFC83A"))):
        u = (p + i / 3) % 1.0
        y, fade = 27 - 21 * u, min(1.0, 5 * u, 4 * (1 - u))
        x += 1.2 * _wave(p, 1, i / 3)
        notes.append(_g(_ellipse(x, y, 1.9, 1.4, color) + _line(x + 1.5, y, x + 1.5, y - 5, color, 0.9) + _line(x + 1.5, y - 5, x + 3.6, y - 3.6, color, 1.1), "", fade))
    return _svg("".join(notes) + left + right, "-3.5 -4 43 43")


# -- Mother's Day -------------------------------------------------------------


def bouquet(p: float) -> str:
    parts = _parts("bouquet")  # leaves, stems, then two petals for each of four tulips
    blooms = []
    for i, (x, y) in enumerate(((11, 10), (21, 19), (8, 20), (20, 8))):
        blooms.append(_g(parts[2 + 2 * i] + parts[3 + 2 * i], f"rotate({5 * _wave(p, 1, i * 0.27):.2f} 22 24) " + _scale_about(x, y, 1.04 + 0.1 * _wave(p, 2, i / 4))))
    flowers = _g(parts[0].replace("#3E721D", "#3F8F22") + parts[1] + "".join(blooms), f"rotate({3.5 * _wave(p):.2f} 34 34)")
    love = "".join(_parts("heart"))
    hearts = []
    for i, x in enumerate((30.0, 34.0, 27.5)):
        u = (p + i / 3) % 1.0
        size = 0.15 + 0.07 * u
        hearts.append(_g(love, f"translate({x + 1.5 * _wave(p, 1, i / 3) - 18 * size:.2f} {17 - 19 * u:.2f}) scale({size:.3f})", min(1.0, 5 * u, 4 * (1 - u))))
    return _svg(flowers + "".join(hearts), "-1.5 -2 39 39")


# -- Memorial Day -------------------------------------------------------------


def poppy(p: float) -> str:
    sway = _wave(p)
    x, y = 18 + 1.8 * sway, 13.5 + 0.4 * abs(sway)
    stem = [(18 + (x - 18) * u * u + 1.2 * math.sin(math.pi * u), 37 + (y - 37) * u) for u in (k / 10 for k in range(11))]
    leaves = "".join(_g(_ellipse(4.6, 0, 4.8, 1.5, "#4FA83A"), f"translate(18.6 {ly}) rotate({turn + 4 * _wave(p, 1, 0.15):.2f})") for ly, turn in ((31, -32), (33.5, -146)))
    petals = []
    for deg, color in ((-90, "#C4122F"), (90, "#C4122F"), (180, "#E8203A"), (0, "#E8203A")):
        flutter = 1 + 0.05 * _wave(p, 2, deg / 360)
        petals.append(_g(_ellipse(5.4, 0, 6.6 * flutter, 7.4, color) + _ellipse(9, 0, 1.8, 4.5, "#FF6070", 0.45), f"rotate({deg})"))
    heart_ = _circle(0, 0, 3.6, "#1E1630") + _circle(0, 0, 1.5, "#7FA650")
    heart_ += "".join(_circle(4.5 * math.cos(TAU * k / 10), 4.5 * math.sin(TAU * k / 10), 0.55, "#FFD24D") for k in range(10))
    flower = _g("".join(petals) + heart_, f"translate({x:.2f} {y:.2f}) rotate({8 * sway:.2f}) scale(1 0.93)")
    return _svg(_polyline(stem, "#4FA83A", 1.7) + leaves + flower)


# -- Father's Day -------------------------------------------------------------


def necktie(p: float) -> str:
    parts = _parts("necktie")  # shirt, tie, tie shadow, knot, collar left and right, collar back
    swing = 11 * _wave(p) * (0.75 + 0.25 * _wave(p, 2))
    stripes = "".join(_line(8, y, 28, y - 9, "#FFD24D", 1.7) for y in (22, 28.5, 35))
    outline = parts[1].split(' d="')[1].split('"')[0]
    clip = f'<defs><clipPath id="tie"><path d="{outline}"/></clipPath></defs>'
    tie = _g(parts[1] + f'<g clip-path="url(#tie)">{stripes}</g>' + parts[2], f"rotate({swing:.2f} 18 7)")
    knot = _g(parts[3], f"rotate({0.3 * swing:.2f} 18 4)")
    buttons = "".join(_circle(18, y, 0.9, "#E8F6FF") for y in (20, 27, 33))
    shirt = parts[0].replace("#88C9F9", "#5FB4F4")
    return _svg(clip + shirt + buttons + tie + parts[6] + parts[4] + parts[5] + knot)


# -- Bastille Day -------------------------------------------------------------


def eiffel_tower(p: float) -> str:
    out = []
    for x, y, r, outer, inner, launch in ((7, 8, 7.5, "#3E7BFF", "#BFD4FF", 0.0), (29, 7, 7.5, "#FF2E4C", "#FFB0B8", 0.33), (28.5, 20, 6, "#FFFFFF", "#FFF0A0", 0.66)):
        q = (p - launch) % 1.0
        if q < 0.6:
            out.append(_burst(x, y, r, outer, inner, 10, q / 0.6))
    iron, lit = "#C98A3C", "#F0B45C"

    def half(y: float) -> float:
        """The tower's half-width at height `y`: the famous concave sweep."""
        return 0.7 + 10.3 * _ramp(y, 3, 35) ** 2.3

    ys = [3 + k for k in range(33)]
    sides = [(18 - half(y), y) for y in ys] + [(18 + half(y), y) for y in reversed(ys)]
    # The arch and the gap between the legs are holes, so a background shows through.
    out.append(f'<path fill="{iron}" fill-rule="evenodd" d="M{"L".join(f"{x:.2f} {y:.2f}" for x, y in sides)}Z'
               'M12.2 35Q12.6 28.6 18 28.6 23.4 28.6 23.8 35ZM18 17.5 19.2 23.2H16.8Z"/>')
    for y, w in ((15.8, 3.2), (25.2, 6.4)):
        out.append(_line(18 - w, y, 18 + w, y, lit, 1.8))
    out.append(_line(18, 0.5, 18, 4, lit, 1.0))
    rng = random.Random(14)
    for i in range(16):  # the hourly sparkle
        y = rng.uniform(5, 34)
        x = 18 + rng.choice((-1, 1)) * half(y) * (0.8 if y > 27 else rng.uniform(0, 0.9))
        glint = _wave(p, 3, rng.random())
        if glint > 0.1:
            out.append(_sparkle(x, y, 2.2 * glint, "#FFF8D0", 0.3))
    return _svg("".join(out))


# -- Labor Day ----------------------------------------------------------------


def hammer_and_wrench(p: float) -> str:
    parts = _parts("tools")  # wrench, hammer handle, hammer head
    # Wind up, then clink together at p=0.5 and rebound.
    if p < 0.5:
        apart = math.sin(math.pi * _ramp(p, 0.0, 0.5)) ** 1.5 if p > 0.25 else _ramp(p, 0.0, 0.25) ** 2 * (3 - 2 * _ramp(p, 0.0, 0.25))
    else:
        apart = 0.25 * math.sin(math.pi * _ramp(p, 0.5, 0.72))
    wrench = _g(parts[0].replace("#8899A6", "#A9BCCB"), f"rotate({9 * apart:.2f} 5 31)")
    hammer = _g(parts[1] + parts[2].replace("#66757F", "#8397A6"), f"rotate({-14 * apart:.2f} 33 33)")
    out = [wrench, hammer]
    s = _ramp(p, 0.5, 0.75)
    if 0 < s < 1:
        for deg in (-145, -117, -90, -63, -35):
            a = math.radians(deg)
            r0, r1 = 3 + 6 * s, 5 + 7 * _ease_out(s)
            out.append(_line(18 + r0 * math.cos(a), 12 + r0 * math.sin(a), 18 + r1 * math.cos(a), 12 + r1 * math.sin(a), "#FFE066", 1.5, 1 - s * s))
    return _svg("".join(out), "-5 -4 43 43")


# -- Indigenous Peoples' Day --------------------------------------------------


def feather(p: float) -> str:
    # Lifted a little from the original browns, which are too dark for the panel.
    body = "".join(_parts("feather")).replace("#662113", "#8E3A1E").replace("#D99E82", "#F4E3D0")
    drift = _wave(p)
    return _svg(_g(body, f"translate({1.8 * drift:.2f} {1.6 * _wave(p, 2, 0.25):.2f}) rotate({13 * drift:.2f} 18 18)"), "-5 -4.5 46 46")


# -- Day of the Dead ----------------------------------------------------------


def sugar_skull(p: float) -> str:
    bone = _parts("skull")[0].replace("#CCD6DD", "#F6F1EA")

    def blossom(x: float, y: float, r: float, petals: int, color: str, middle: str, turn: float) -> str:
        ring = "".join(_circle(x + r * 0.62 * math.cos(a), y + r * 0.62 * math.sin(a), r * 0.45, color) for a in (TAU * (k + turn) / petals for k in range(petals)))
        return ring + _circle(x, y, r * 0.5, middle)

    out = [bone]
    for x, color, way in ((10.8, "#FF2E88", 1), (25.2, "#19A7E0", -1)):
        out.append(_circle(x, 14.5, 5.7, "#1E0F30"))
        out.append(blossom(x, 14.5, 5.6, 8, color, _mix("#FFC22E", "#FFF6B0", 0.5 + 0.5 * _wave(p, 2)), way * 2 * p))
    out.append(blossom(18, 5.2, 4.2, 6, "#FF8A1E", "#E8203A", p))
    out.append('<path fill="#1E0F30" d="M18 20.2Q20.8 22 20.3 24 19 25 18 23.6 17 25 15.7 24 15.2 22 18 20.2Z"/>')
    for side in (-1, 1):
        for k, color in enumerate(("#12B054", "#9A35E0", "#FFC22E")):
            out.append(_circle(18 + side * (14 - 2.1 * k), 21.3 + 2.0 * k, 1.05, color))
    out += [_line(x, 29, x, 33.5, "#1E0F30", 0.9) for x in (12.4, 18, 23.6)]
    out.append(_line(9.5, 28.6, 26.5, 28.6, "#FF2E88", 1.0))
    return _svg(_g("".join(out), f"translate(0 {-0.9 * abs(_wave(p, 1)):.2f}) rotate({7 * _wave(p):.2f} 18 32)"), "-2.5 -3 41 41")


# -- Guy Fawkes Night ---------------------------------------------------------


def bonfire(p: float) -> str:
    parts = _parts("fire")  # outer flame, inner flame
    lick = 0.92 + 0.06 * _wave(p, 2) + 0.05 * _wave(p, 5, 0.3)
    inner = 0.95 + 0.12 * _wave(p, 3, 0.4) + 0.07 * _wave(p, 4, 0.1)
    out = [_circle(18, 20, 16 + _wave(p, 3), "#FF7A1E", 0.18)]
    rng = random.Random(5)
    for i in range(14):
        x, phase = rng.uniform(6, 30), rng.random()
        u = (p * rng.choice((1, 2)) + phase) % 1.0
        out.append(_circle(x + 2 * math.sin(TAU * (u + phase)), 20 - 26 * u, 0.9 * (1 - 0.5 * u), "#FFD24D", min(1.0, 3 * (1 - u))))
    out.append(_g(parts[0], f"translate(18 32) skewX({5 * _wave(p, 2, 0.2):.2f}) scale(0.84 {0.84 * lick:.3f}) translate(-18 -36)"))
    out.append(_g(parts[1].replace("#FFCC4D", "#FFE066"), f"translate(18 32) skewX({-6 * _wave(p, 3):.2f}) scale(0.84 {0.84 * inner:.3f}) translate(-18 -36)"))
    for x1, y1, x2, y2, color in ((4, 34.5, 29, 29.5, "#8A5230"), (7, 29.5, 32, 34.5, "#A8683C")):
        out.append(_line(x1, y1, x2, y2, color, 4))
        end = (x1, y1) if color == "#8A5230" else (x2, y2)
        out.append(_circle(*end, 1.3, "#E0B080"))
    return _svg("".join(out), "-0.5 -1.5 38.5 38.5")


# -- Veterans Day -------------------------------------------------------------


def medal(p: float) -> str:
    parts = _parts("medal")  # three ribbon bands, then the medal: rim, face, star
    swing = 8 * _wave(p)
    gleam = -8 + 34 * _ramp(p, 0.15, 0.55)
    clip = '<defs><clipPath id="face"><circle cx="18" cy="28" r="8"/></clipPath></defs>'
    shine = f'<g clip-path="url(#face)">{_line(gleam + 6, 18, gleam - 2, 38, "#FFFFFF", 2.6, 0.75)}</g>'
    out = clip + "".join(parts) + shine
    size = 4 * math.sin(math.pi * _ramp(p, 0.5, 0.8))
    if size > 0.2:
        out += _sparkle(23.5, 23, size, "#FFFFFF")
    return _svg(_g(out, f"rotate({swing:.2f} 18 0)"), "0 0 36.5 36.5")


# -- Hanukkah -----------------------------------------------------------------


def menorah(p: float) -> str:
    gold, pale = "#E8A82A", "#FFD978"
    out = []
    for i in range(4, 0, -1):
        r = 4.1 * i
        out.append(f'<path d="M{18 - r:.1f} 15V16A{r:.1f} {r * 0.92:.2f} 0 0 0 {18 + r:.1f} 16V15" fill="none" stroke="{gold}" stroke-width="1.4"/>')
    out.append(_line(18, 12, 18, 34, pale, 1.8))
    out.append(_poly([(18, 32), (25, 36.5), (11, 36.5)], gold) + _line(10.5, 36.3, 25.5, 36.3, pale, 1.6))
    # The shamash first, then the others from left to right; all go out together.
    order = [0] + [side * k for side, ks in ((-1, (4, 3, 2, 1)), (1, (1, 2, 3, 4))) for k in ks]
    for n, slot in enumerate(order):
        x, top = 18 + 4.1 * slot, 5.5 if slot == 0 else 9.5
        out.append(_line(x, 13.5 if slot else 11.5, x, top, "#4F9BFF" if slot else "#FFFFFF", 1.6))
        born = 0.03 + 0.055 * n
        lit = _ramp(p, born, born + 0.04) * (1 - _ramp(p, 0.95, 1.0))
        if lit > 0:
            flicker = 1 + 0.12 * _wave(p, 7, n * 0.3) + 0.08 * _wave(p, 11, n * 0.17)
            out.append(_circle(x, top - 2.6, 3.0 * lit, "#FF9A2E", 0.35))
            out.append(_ellipse(x, top - 2.8, 1.35 * lit, 2.5 * lit * flicker, "#FFB02E"))
            out.append(_ellipse(x, top - 2.3, 0.75 * lit, 1.4 * lit, "#FFF8D0"))
    return _svg("".join(out), "-1 -0.5 38 38")


# icon id -> (frame function, loop length in seconds)
ANIMATIONS: dict[str, tuple[Callable[[float], str], float]] = {
    "clinking_glasses_animated": (clinking_glasses, 2.0),
    "champagne_bottle_animated": (champagne_bottle, 2.5),
    "fireworks_animated": (fireworks, 3.0),
    "mirror_ball_animated": (mirror_ball, 2.0),
    "partying_face_animated": (partying_face, 2.0),
    "party_hat_animated": (party_hat, 2.0),
    "heart_animated": (heart, 1.5),
    "cupid_arrow_animated": (cupid_arrow, 2.5),
    "shamrock_animated": (shamrock, 2.5),
    "rainbow_animated": (rainbow, 3.0),
    "egg_animated": (egg, 3.0),
    "bunny_animated": (bunny, 2.5),
    "flag_animated": (flag, 1.5),
    "pumpkin_animated": (pumpkin, 2.0),
    "ghost_animated": (ghost, 2.5),
    "oil_lamp_animated": (oil_lamp, 2.0),
    "string_lights_animated": (string_lights, 1.5),
    "turkey_animated": (turkey, 2.0),
    "pie_animated": (pie, 2.0),
    "lantern_animated": (lantern, 2.5),
    "paper_fan_animated": (paper_fan, 2.5),
    "tree_animated": (tree, 2.0),
    "santa_hat_animated": (santa_hat, 2.5),
    "santa_sleigh_animated": (santa_sleigh, 4.0),
    "snowfall_animated": (snowfall, 4.0),
    "snowman_animated": (snowman, 3.0),
    "birthday_cake_animated": (birthday_cake, 4.0),
    "balloons_animated": (balloons, 3.0),
    "present_animated": (present, 3.0),
    "dove_animated": (dove, 2.0),
    "lincoln_animated": (lincoln, 3.0),
    "clown_animated": (clown, 2.5),
    "cross_animated": (cross, 4.0),
    "carnival_mask_animated": (carnival_mask, 2.5),
    "maypole_animated": (maypole, 4.0),
    "maracas_animated": (maracas, 2.0),
    "bouquet_animated": (bouquet, 3.0),
    "poppy_animated": (poppy, 3.0),
    "necktie_animated": (necktie, 2.0),
    "juneteenth_flag_animated": (juneteenth_flag, 1.5),
    "eiffel_tower_animated": (eiffel_tower, 3.0),
    "french_flag_animated": (french_flag, 1.5),
    "hammer_and_wrench_animated": (hammer_and_wrench, 1.5),
    "feather_animated": (feather, 3.0),
    "sugar_skull_animated": (sugar_skull, 2.5),
    "bonfire_animated": (bonfire, 2.0),
    "medal_animated": (medal, 2.5),
    "menorah_animated": (menorah, 4.0),
}
