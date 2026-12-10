"""24-hour lighting keyframes, color interpolation, and Tiled color parsing."""

from __future__ import annotations

from typing import Any, List, Tuple

RGB = Tuple[int, int, int]
LightingKeyframe = Tuple[float, RGB, RGB, int, RGB, RGB, float]

# Smooth 24-hour lighting keyframes:
# (hour_float, sky_top_rgb, sky_bottom_rgb, star_alpha, room_tint_rgb, window_glow_rgb, glow_strength)
DAY_NIGHT_KEYFRAMES: List[LightingKeyframe] = [
    (0.0,   (18,  26,  68),  (38,  52, 112), 255, (124, 136, 184), (138, 168, 240), 1.00),  # Midnight
    (4.5,   (22,  32,  78),  (48,  64, 126), 235, (130, 142, 188), (144, 174, 242), 0.95),  # Pre-dawn
    (6.0,   (154, 168, 214), (253, 206, 178),  40, (224, 206, 204), (255, 204, 170), 0.72),  # Sunrise
    (8.0,   (164, 224, 246), (248, 228, 206),   0, (252, 246, 238), (252, 244, 226), 0.48),  # Morning
    (12.0,  (148, 218, 248), (214, 242, 252),   0, (255, 255, 255), (236, 248, 255), 0.40),  # Noon
    (15.5,  (156, 220, 248), (222, 244, 252),   0, (255, 252, 246), (244, 248, 252), 0.44),  # Afternoon
    (18.0,  (186, 152, 196), (252, 174, 126),  35, (246, 206, 180), (255, 184, 136), 0.80),  # Sunset
    (19.75, (58,  68,  128), (138, 108, 154), 190, (170, 162, 202), (180, 180, 238), 0.92),  # Dusk
    (21.0,  (20,  28,  74),  (42,  56, 116), 255, (126, 138, 186), (140, 170, 242), 1.00),  # Night
    (24.0,  (18,  26,  68),  (38,  52, 112), 255, (124, 136, 184), (138, 168, 240), 1.00),  # Midnight wrap
]


def lerp_float(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_int(a: int, b: int, t: float) -> int:
    return int(round(a + (b - a) * t))


def lerp_rgb(c1: RGB, c2: RGB, t: float) -> RGB:
    return (
        lerp_int(c1[0], c2[0], t),
        lerp_int(c1[1], c2[1], t),
        lerp_int(c1[2], c2[2], t),
    )


def parse_color_property(raw_color: Any, default: RGB = (255, 214, 152)) -> RGB:
    """Parses Tiled hex (#RRGGBB / #AARRGGBB) or 'R,G,B' strings into an RGB tuple."""
    if isinstance(raw_color, (tuple, list)) and len(raw_color) >= 3:
        return (
            max(0, min(255, int(raw_color[0]))),
            max(0, min(255, int(raw_color[1]))),
            max(0, min(255, int(raw_color[2]))),
        )

    if isinstance(raw_color, str):
        val = raw_color.strip()
        if val.startswith("#"):
            hex_str = val[1:]
            if len(hex_str) == 8:
                hex_str = hex_str[2:]
            if len(hex_str) == 6:
                try:
                    return (
                        int(hex_str[0:2], 16),
                        int(hex_str[2:4], 16),
                        int(hex_str[4:6], 16),
                    )
                except ValueError:
                    return default
        elif "," in val:
            parts = [p.strip() for p in val.split(",")]
            if len(parts) >= 3:
                try:
                    return (
                        max(0, min(255, int(float(parts[0])))),
                        max(0, min(255, int(float(parts[1])))),
                        max(0, min(255, int(float(parts[2])))),
                    )
                except ValueError:
                    return default

    return default


def sample_day_night_lighting(
    hour_float: float,
) -> Tuple[RGB, RGB, int, RGB, RGB, float]:
    """Interpolates sky gradient, star opacity, room tint, and window glow for an hour."""
    hour = hour_float % 24.0
    for idx in range(len(DAY_NIGHT_KEYFRAMES) - 1):
        h0, top0, bot0, star0, tint0, wglow0, glow0 = DAY_NIGHT_KEYFRAMES[idx]
        h1, top1, bot1, star1, tint1, wglow1, glow1 = DAY_NIGHT_KEYFRAMES[idx + 1]
        if h0 <= hour <= h1:
            span = max(1e-6, h1 - h0)
            t = (hour - h0) / span
            return (
                lerp_rgb(top0, top1, t),
                lerp_rgb(bot0, bot1, t),
                lerp_int(star0, star1, t),
                lerp_rgb(tint0, tint1, t),
                lerp_rgb(wglow0, wglow1, t),
                lerp_float(glow0, glow1, t),
            )

    _, top_f, bot_f, star_f, tint_f, wglow_f, glow_f = DAY_NIGHT_KEYFRAMES[0]
    return top_f, bot_f, star_f, tint_f, wglow_f, glow_f