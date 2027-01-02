"""Full-screen falling confetti, drawn behind the birthday countdown."""

from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw

_COLORS = [(255, 59, 92), (255, 200, 58), (53, 184, 255), (75, 217, 100), (183, 123, 255), (255, 138, 62)]
_AREA_PER_PIECE = 150  # canvas pixels per piece of confetti
_MARGIN = 4  # pieces enter and leave fully off-screen


def draw_confetti(img: Image.Image, t: float) -> None:
    """Scatter confetti over `img` as it looks at epoch time `t` (seconds).

    Each piece's position is a pure function of `t`, so there is no state to
    carry between frames; the fixed seed keeps the pieces themselves stable.
    """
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
            color = tuple(c * 6 // 10 for c in color)
        pw, ph = (3, 2) if abs(face) > 0.5 else (3, 1)
        if i % 2:
            pw, ph = ph, pw
        x0, y0 = round(x), round(y)
        draw.rectangle((x0, y0, x0 + pw - 1, y0 + ph - 1), fill=color)
