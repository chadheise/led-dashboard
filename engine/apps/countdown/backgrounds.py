"""Full-screen animations drawn behind a countdown's graphic and text.

Each one paints a whole frame for epoch time `t` (seconds). Everything is a pure
function of `t`, seeded per object, so there is no state to carry between frames.
They run on every frame on the Pi: keep to a few dozen cheap PIL calls.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from functools import lru_cache

from PIL import Image, ImageDraw

Color = tuple[int, int, int]


def _shade(color: Color, level: float) -> Color:
    return (int(color[0] * level), int(color[1] * level), int(color[2] * level))


# -- Confetti -----------------------------------------------------------------

_COLORS = [(255, 59, 92), (255, 200, 58), (53, 184, 255), (75, 217, 100), (183, 123, 255), (255, 138, 62)]
_AREA_PER_PIECE = 150  # canvas pixels per piece of confetti
_MARGIN = 4  # pieces enter and leave fully off-screen


def draw_confetti(img: Image.Image, t: float) -> None:
    """Confetti tumbling down."""
    w, h = img.size
    draw = ImageDraw.Draw(img)
    rng = random.Random(19)
    count = max(8, w * h // _AREA_PER_PIECE)
    for i in range(count):
        # Golden-ratio columns spread the pieces evenly across any width.
        x = w * ((i * 0.618034) % 1.0)
        start, speed = rng.random(), rng.uniform(7.0, 14.0)
        sway, phase = rng.uniform(1.0, 2.5), rng.uniform(0, math.tau)
        x += sway * math.sin(1.7 * t + phase)
        y = (start * (h + 2 * _MARGIN) + speed * t) % (h + 2 * _MARGIN) - _MARGIN
        # Tumbling: the piece thins out edge-on and its back is darker.
        face = math.sin(rng.uniform(2.5, 5.0) * t + phase)
        color = _COLORS[i % len(_COLORS)]
        if face < 0:
            color = _shade(color, 0.6)
        pw, ph = (3, 2) if abs(face) > 0.5 else (3, 1)
        if i % 2:
            pw, ph = ph, pw
        x0, y0 = round(x), round(y)
        draw.rectangle((x0, y0, x0 + pw - 1, y0 + ph - 1), fill=color)


# -- Snow ---------------------------------------------------------------------


def draw_snow(img: Image.Image, t: float) -> None:
    """Snow drifting down: small dim flakes far off, big bright ones up close."""
    w, h = img.size
    draw = ImageDraw.Draw(img)
    rng = random.Random(23)
    for i in range(max(12, w * h // 130)):
        near = rng.random()
        x = w * ((i * 0.618034) % 1.0)
        start, phase = rng.random(), rng.uniform(0, math.tau)
        x = round(x + (1 + 2 * near) * math.sin((0.5 + 0.5 * near) * t + phase))
        y = round((start * (h + 6) + (3.5 + 6.5 * near) * t) % (h + 6) - 3)
        color = _shade((225, 240, 255), 0.35 + 0.6 * near)
        if near > 0.88:  # a little six-pointed flake, as far as 3x3 pixels allow
            draw.line((x - 1, y, x + 1, y), fill=color)
            draw.line((x, y - 1, x, y + 1), fill=color)
        elif near > 0.6:
            draw.rectangle((x, y, x + 1, y + 1), fill=color)
        else:
            draw.point((x, y), fill=color)


# -- Stars --------------------------------------------------------------------

_STAR_COLORS = [(255, 255, 255), (255, 240, 190), (190, 215, 255)]


def draw_stars(img: Image.Image, t: float) -> None:
    """A still night sky whose stars twinkle, the brightest ones flaring."""
    w, h = img.size
    draw = ImageDraw.Draw(img)
    rng = random.Random(31)
    for i in range(max(12, w * h // 190)):
        x, y = int(w * ((i * 0.618034) % 1.0)), rng.randrange(h)
        wave = 0.5 + 0.5 * math.sin(rng.uniform(0.9, 2.4) * t + rng.uniform(0, math.tau))
        color = _STAR_COLORS[i % len(_STAR_COLORS)]
        if i % 5:
            draw.point((x, y), fill=_shade(color, 0.2 + 0.8 * wave * wave))
            continue
        glow = _shade(color, 0.75 * wave**2)
        reach = 1 + (wave > 0.85)
        draw.line((x - reach, y, x + reach, y), fill=glow)
        draw.line((x, y - reach, x, y + reach), fill=glow)
        draw.point((x, y), fill=_shade(color, 0.3 + 0.7 * wave))


# -- Fireworks ----------------------------------------------------------------

_SHELL_COLORS = [(255, 46, 76), (47, 155, 255), (255, 200, 50), (61, 220, 90), (190, 110, 255), (255, 250, 235)]


def draw_fireworks(img: Image.Image, t: float) -> None:
    """Rockets climbing and bursting, staggered across the width."""
    w, h = img.size
    draw = ImageDraw.Draw(img)
    launchers = max(2, round(w / 36))
    rise, burn = 0.7, 1.7  # seconds
    for slot in range(launchers):
        period = 2.9 + 0.5 * ((slot * 0.618034) % 1.0)
        turn, age = divmod(t + slot * 0.381966 * period, period)
        rng = random.Random(slot * 1_000_003 + int(turn))
        # Every launch picks a fresh spot within its launcher's share of the sky.
        x = w * (slot + rng.uniform(0.15, 0.85)) / launchers
        y = h * rng.uniform(0.2, 0.55)
        color = rng.choice(_SHELL_COLORS)
        if age < rise:
            head = h + (y - h) * (1 - (1 - age / rise) ** 2)
            draw.line((x, head + 1, x, head + 4), fill=_shade(color, 0.45))
            draw.point((x, head), fill=(255, 240, 190))
        elif age < rise + burn:
            _draw_burst(draw, x, y, min(22.0, h * rng.uniform(0.32, 0.5)), color, (age - rise) / burn)


def _draw_burst(draw: ImageDraw.ImageDraw, x: float, y: float, radius: float, color: Color, age: float) -> None:
    """One shell exploding; `age` runs 0 (ignition) to 1 (burnt out)."""
    spokes = 14 if radius > 14 else 10
    fade = 1.0 if age < 0.6 else 2.5 * (1 - age)
    tail = age * 0.6  # sparks trail back along the path they flew

    def spark(i: int, at: float) -> tuple[float, float]:
        angle = math.tau * (i + 0.5) / spokes
        reach = radius * (1 - (1 - at) ** 3) * (0.72 if i % 2 else 1.0)
        return x + math.cos(angle) * reach, y + math.sin(angle) * reach + 0.45 * radius * at * at

    for i in range(spokes):
        tip = spark(i, age)
        draw.line((*spark(i, tail), *tip), fill=_shade(color, 0.85 * fade))
        draw.point(tip, fill=_shade((255, 245, 205), fade))
    if age < 0.12:
        draw.ellipse((x - 1.5, y - 1.5, x + 1.5, y + 1.5), fill=(255, 255, 255))


# -- Halloween fliers ----------------------------------------------------------

_SPRITE_COLORS = {
    "W": (196, 200, 224), "K": (20, 16, 40),  # ghost sheet, eyes
    "P": (136, 62, 214), "O": (255, 140, 26), "G": (98, 200, 74),  # witch's clothes, hatband, skin
    "R": (190, 84, 30), "B": (168, 106, 52), "Y": (236, 184, 72),  # hair, broomstick, bristles
    "M": (132, 112, 178), "E": (255, 120, 20),  # bat (black would vanish on the panel), its eyes
}
_GHOST = ["...WWWW...", "..WWWWWW..", ".WWWWWWWW.", ".WWWKWWKW.", ".WWWKWWKW.", "WWWWWWWWWW",
          ".WWWWKKWW.", ".WWWWWWWW.", ".WWWWWWWW."]
_GHOST_HEMS = [[".WWWWWWWW.", ".WW.WW.WW."], [".WWWWWWWW.", ".W.WW.WW.W"]]
_WITCH = [  # facing right
    ".......P........",
    "........PP......",
    "........PPP.....",
    "........OOO.....",
    "......PPPPPPP...",
    "......RRGKG.....",
    ".....RRRGGGG....",
    "...PPPPPPG......",
    "..PPPPPPPPGG....",
    "YY..PPPPPPP.....",
    "YYYYBBPPPPBBBBBB",
    "YY......PP......",
    "........KK......",
]
_BATS = [  # wings up, level, down
    ["M...........M", "MM..M...M..MM", "MMM.MMMMM.MMM", ".MMMMEMEMMMM.", "...MMMMMMM...", ".....MMM.....", "............."],
    [".............", "....M...M....", ".MMMMMMMMMMM.", "MMMMMEMEMMMMM", "MM.MMMMMMM.MM", "M....MMM....M", "............."],
    [".............", "....M...M....", "....MMMMM....", "..MMMEMEMMM..", ".MMMMMMMMMMM.", "MMM..MMM..MMM", "M...........M"],
]


def _sprite(rows: list[str]) -> Image.Image:
    sprite = Image.new("RGBA", (len(rows[0]), len(rows)))
    for y, row in enumerate(rows):
        for x, key in enumerate(row):
            if key != ".":
                sprite.putpixel((x, y), (*_SPRITE_COLORS[key], 255))
    return sprite


def _both_ways(right: Image.Image) -> tuple[Image.Image, Image.Image]:
    """The sprite heading left, then heading right."""
    return right.transpose(Image.Transpose.FLIP_LEFT_RIGHT), right


# kind -> (animation frames, frames per second, speed range, bob height, bob rate)
_FLIERS = {
    "ghost": ([_both_ways(_sprite(_GHOST + hem)) for hem in _GHOST_HEMS], 2.5, (6, 10), 2.0, 1.6),
    "witch": ([_both_ways(_sprite(_WITCH))], 1.0, (15, 21), 1.0, 2.6),
    "bat": ([_both_ways(_sprite(_BATS[k])) for k in (0, 1, 2, 1)], 11.0, (10, 17), 3.5, 3.1),
}


def _draw_fliers(img: Image.Image, t: float, kinds: Sequence[str], spacing: int) -> None:
    """Fly `kinds` in turn across the screen, one per `spacing` pixels of width."""
    w, h = img.size
    for i in range(max(3, round(w / spacing))):
        frames, fps, speeds, bob, bob_rate = _FLIERS[kinds[i % len(kinds)]]
        rng = random.Random(400 + i)
        right = rng.random() < 0.5
        span = w + 40  # each flier leaves the screen completely before returning
        lap, along = divmod(rng.uniform(*speeds) * t + span * ((i * 0.618034) % 1.0), span)
        sprite = frames[int(fps * t + i) % len(frames)][right]
        x = along - 20 if right else w + 20 - along
        # Each lap takes a new height; golden-ratio steps keep the fliers apart.
        y = (h - sprite.height) * ((0.15 + i * 0.618034 + int(lap) * 0.381966) % 1.0)
        y += bob * math.sin(bob_rate * t + i)
        img.paste(sprite, (round(x), round(y)), sprite)


def draw_halloween_mix(img: Image.Image, t: float) -> None:
    """Ghosts bobbing, witches zipping past on broomsticks, bats flapping about."""
    _draw_fliers(img, t, ("ghost", "witch", "bat"), 32)


def draw_ghosts(img: Image.Image, t: float) -> None:
    _draw_fliers(img, t, ("ghost",), 36)


def draw_witches(img: Image.Image, t: float) -> None:
    _draw_fliers(img, t, ("witch",), 46)


def draw_bats(img: Image.Image, t: float) -> None:
    _draw_fliers(img, t, ("bat",), 26)


# -- Waving flag --------------------------------------------------------------

_FLAG_FPS = 12
_FLAG_FRAMES = 18  # one loop of the ripple
_FLAG_LEVEL = 0.5  # dimmed, so the countdown stands out against it


@lru_cache(maxsize=2)
def _flat_flag(w: int, h: int) -> Image.Image:
    """The Stars and Stripes filling w x h exactly."""
    flag = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(flag)
    edges = [round(i * h / 13) for i in range(14)]
    for i in range(13):
        color = (210, 30, 50) if i % 2 == 0 else (225, 225, 225)
        draw.rectangle((0, edges[i], w, edges[i + 1] - 1), fill=color)
    cw, ch = min(round(h * 0.95), w * 2 // 5), edges[7]
    draw.rectangle((0, 0, cw - 1, ch - 1), fill=(35, 55, 165))
    pitch = 5 if h < 48 else 6  # as many stars as the panel can resolve
    for row, y in enumerate(range(pitch // 2, ch - 1, pitch - 1)):
        for x in range(pitch // 2 + (row % 2) * (pitch // 2), cw - 1, pitch):
            draw.point((x, y), fill=(255, 255, 255))
    return flag


@lru_cache(maxsize=2 * _FLAG_FRAMES)
def _flag_frame(w: int, h: int, frame: int) -> Image.Image:
    """One frame of the ripple. Cached, so each is only ever built once."""
    amp = max(1.5, h / 20)
    pad = math.ceil(amp)
    # The flag overfills the screen so the ripple never uncovers an edge.
    flat = _flat_flag(w, h + 2 * pad)
    out = Image.new("RGB", (w, h))
    shadow = Image.new("L", (w, 1))
    for x in range(w):
        angle = math.tau * (x / 72 - frame / _FLAG_FRAMES)
        dy = pad + round(amp * min(1.0, 0.3 + x / 60) * math.sin(angle))
        out.paste(flat.crop((x, dy, x + 1, dy + h)), (x, 0))
        shadow.putpixel((x, 0), int(255 * _FLAG_LEVEL * (0.72 + 0.28 * math.cos(angle))))
    return Image.composite(out, Image.new("RGB", (w, h)), shadow.resize((w, h)))


def draw_waving_flag(img: Image.Image, t: float) -> None:
    """The Stars and Stripes rippling across the whole screen."""
    img.paste(_flag_frame(img.width, img.height, int(t * _FLAG_FPS) % _FLAG_FRAMES))


# background id -> (label, draw function)
BACKGROUNDS: dict[str, tuple[str, Callable[[Image.Image, float], None]]] = {
    "confetti": ("Confetti", draw_confetti),
    "fireworks": ("Fireworks", draw_fireworks),
    "halloween_mix": ("Ghosts, witches & bats", draw_halloween_mix),
    "ghosts": ("Ghosts", draw_ghosts),
    "witches": ("Witches", draw_witches),
    "bats": ("Bats", draw_bats),
    "waving_flag": ("Waving flag", draw_waving_flag),
    "snow": ("Falling snow", draw_snow),
    "stars": ("Twinkling stars", draw_stars),
}
