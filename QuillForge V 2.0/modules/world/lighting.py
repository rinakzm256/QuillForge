from __future__ import annotations
from datetime import datetime
import math
import random
from typing import Any, Dict, List, Optional, Tuple
import pygame


# Smooth 24-hour lighting keyframes:
# (hour_float, sky_top_rgb, sky_bottom_rgb, star_alpha, room_tint_rgb, window_glow_rgb, glow_strength)
_DAY_NIGHT_KEYFRAMES: List[
    Tuple[
        float,
        Tuple[int, int, int],
        Tuple[int, int, int],
        int,
        Tuple[int, int, int],
        Tuple[int, int, int],
        float,
    ]
] = [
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


def _lerp_float(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _lerp_int(a: int, b: int, t: float) -> int:
    return int(round(a + (b - a) * t))


def _lerp_rgb(
    c1: Tuple[int, int, int],
    c2: Tuple[int, int, int],
    t: float,
) -> Tuple[int, int, int]:
    return (
        _lerp_int(c1[0], c2[0], t),
        _lerp_int(c1[1], c2[1], t),
        _lerp_int(c1[2], c2[2], t),
    )


def parse_color_property(
    raw_color: Any,
    default: Tuple[int, int, int] = (255, 214, 152),
) -> Tuple[int, int, int]:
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


class LightSource:
    """Data representation of a 'light' class map object."""

    def __init__(
        self,
        rect: pygame.Rect,
        color: Tuple[int, int, int] = (255, 214, 152),
        level: float = 1.0,
        radius: Optional[float] = None,
        intensity: float = 1.0,
    ):
        self.rect = rect
        self.color = color
        self.level = max(0.1, float(level))
        self.intensity = max(0.0, min(3.0, float(intensity)))

        base_span = max(float(rect.width), float(rect.height))
        base_radius = max(38.0, base_span * 3.1)
        level_radius_mult = 1.0 + (self.level - 1.0) * 0.62
        self.radius = (
            float(radius) if radius is not None else (base_radius * level_radius_mult)
        )


class DayNightLightingSystem:
    """Manages 1/min cached window skies, ambient room lightmaps, and warm scattered glows."""

    def __init__(
        self,
        pixel_width: int,
        pixel_height: int,
        windows: List[pygame.Rect],
        lights: List[LightSource],
        map_properties: Optional[Dict[str, Any]] = None,
    ):
        self.pixel_width = pixel_width
        self.pixel_height = pixel_height
        self.windows = windows
        self.lights = lights
        self.map_properties: Dict[str, Any] = map_properties or {}

        self._radial_falloff_size: int = 64
        self._radial_falloff: List[List[float]] = self._precompute_radial_falloff(
            self._radial_falloff_size
        )

        self._cached_lighting_minute: int = -1
        self._cached_sky_surfs: List[Tuple[pygame.Rect, pygame.Surface]] = []
        self._cached_room_tint: Tuple[int, int, int] = (255, 255, 255)
        self._has_active_glow: bool = False
        self._ambient_light_surf = pygame.Surface((self.pixel_width, self.pixel_height))
        self._cached_glow_surf = pygame.Surface((self.pixel_width, self.pixel_height))

    def invalidate_cache(self) -> None:
        self._cached_lighting_minute = -1

    @staticmethod
    def _precompute_radial_falloff(size: int) -> List[List[float]]:
        """Precomputes a broad, soft-centered scatter curve in [0.0, 1.0]."""
        center = (size - 1) / 2.0
        grid: List[List[float]] = []
        for y in range(size):
            dy = (y - center) / center
            row: List[float] = []
            for x in range(size):
                dx = (x - center) / center
                dist = math.hypot(dx, dy)
                if dist >= 1.0:
                    row.append(0.0)
                else:
                    w = 0.5 * (1.0 + math.cos(math.pi * dist))
                    row.append(w ** 1.15)
            grid.append(row)
        return grid

    def _create_radial_sprite(
        self,
        width: int,
        height: int,
        color: Tuple[int, int, int],
        scale: float = 1.0,
    ) -> pygame.Surface:
        """Builds an elliptical RGB radial light sprite from the precomputed scatter table."""
        size = self._radial_falloff_size
        base = pygame.Surface((size, size))
        r_base = color[0] * scale
        g_base = color[1] * scale
        b_base = color[2] * scale

        for y in range(size):
            row = self._radial_falloff[y]
            for x in range(size):
                w = row[x]
                if w > 0.0:
                    base.set_at(
                        (x, y),
                        (
                            min(255, int(r_base * w)),
                            min(255, int(g_base * w)),
                            min(255, int(b_base * w)),
                        ),
                    )

        target_w = max(2, int(round(width)))
        target_h = max(2, int(round(height)))
        return pygame.transform.smoothscale(base, (target_w, target_h))

    def _build_window_permeation_sprite(
        self,
        win_rect: pygame.Rect,
        color: Tuple[int, int, int],
        scale: float = 1.0,
    ) -> pygame.Surface:
        """Builds a map-sized feathered light wash streaming from the window into the room."""
        grid_w = max(16, self.pixel_width // 2)
        grid_h = max(16, self.pixel_height // 2)
        low_surf = pygame.Surface((grid_w, grid_h))

        sill_y = float(win_rect.bottom)
        start_y = float(win_rect.centery)
        end_y = float(self.pixel_height)
        span_y = max(1.0, end_y - sill_y)
        ramp_in_span = max(1.0, sill_y - start_y)

        room_mid_x = self.pixel_width * 0.5
        inward_dir = 1.0 if win_rect.centerx < room_mid_x else -1.0

        r_base = color[0] * scale
        g_base = color[1] * scale
        b_base = color[2] * scale

        for gy in range(grid_h):
            wy = (gy + 0.5) * (self.pixel_height / grid_h)
            if wy < start_y:
                continue

            if wy < sill_y:
                t_in = (wy - start_y) / ramp_in_span
                v_weight = 0.55 * (t_in * t_in)
                t_depth = 0.0
            else:
                t_depth = min(1.0, (wy - sill_y) / span_y)
                v_weight = (1.0 - t_depth) ** 1.35

            if v_weight <= 0.002:
                continue

            beam_center_x = win_rect.centerx + inward_dir * (22.0 * t_depth)
            half_width = (win_rect.width * 0.62) + (win_rect.width * 1.15 * t_depth)
            feather_edge = half_width * 0.45
            outer_limit = half_width + feather_edge

            for gx in range(grid_w):
                wx = (gx + 0.5) * (self.pixel_width / grid_w)
                dx = abs(wx - beam_center_x)
                if dx >= outer_limit:
                    continue

                if dx <= half_width - feather_edge:
                    h_weight = 1.0
                else:
                    u = (dx - (half_width - feather_edge)) / max(1.0, 2.0 * feather_edge)
                    u = max(0.0, min(1.0, u))
                    h_weight = 0.5 * (1.0 + math.cos(math.pi * u))

                w = v_weight * h_weight
                if w > 0.002:
                    low_surf.set_at(
                        (gx, gy),
                        (
                            min(255, int(r_base * w)),
                            min(255, int(g_base * w)),
                            min(255, int(b_base * w)),
                        ),
                    )

        return pygame.transform.smoothscale(low_surf, (self.pixel_width, self.pixel_height))

    @staticmethod
    def _sample_day_night_lighting(
        hour_float: float,
    ) -> Tuple[
        Tuple[int, int, int],
        Tuple[int, int, int],
        int,
        Tuple[int, int, int],
        Tuple[int, int, int],
        float,
    ]:
        """Smoothly interpolates sky gradient, star opacity, room tint, and window glow."""
        h = hour_float % 24.0
        for idx in range(len(_DAY_NIGHT_KEYFRAMES) - 1):
            h0, top0, bot0, star0, tint0, wglow0, glow0 = _DAY_NIGHT_KEYFRAMES[idx]
            h1, top1, bot1, star1, tint1, wglow1, glow1 = _DAY_NIGHT_KEYFRAMES[idx + 1]
            if h0 <= h <= h1:
                span = max(1e-6, h1 - h0)
                t = (h - h0) / span
                return (
                    _lerp_rgb(top0, top1, t),
                    _lerp_rgb(bot0, bot1, t),
                    _lerp_int(star0, star1, t),
                    _lerp_rgb(tint0, tint1, t),
                    _lerp_rgb(wglow0, wglow1, t),
                    _lerp_float(glow0, glow1, t),
                )

        _, top_f, bot_f, star_f, tint_f, wglow_f, glow_f = _DAY_NIGHT_KEYFRAMES[0]
        return top_f, bot_f, star_f, tint_f, wglow_f, glow_f

    @staticmethod
    def _build_window_sky_surface(
        rect: pygame.Rect,
        sky_top: Tuple[int, int, int],
        sky_bottom: Tuple[int, int, int],
        star_alpha: int,
    ) -> pygame.Surface:
        """Builds a cached vertical sky gradient surface with subtle pixel stars at night."""
        w = max(1, rect.width)
        h = max(1, rect.height)

        strip = pygame.Surface((1, h))
        denom = max(1, h - 1)
        for y in range(h):
            t = y / denom
            strip.set_at((0, y), _lerp_rgb(sky_top, sky_bottom, t))

        sky_surf = pygame.transform.scale(strip, (w, h))

        if star_alpha > 0:
            rng = random.Random((rect.x * 73856093) ^ (rect.y * 19349663))
            star_layer = pygame.Surface((w, h), pygame.SRCALPHA)
            max_star_y = max(6, int(h * 0.65))
            star_count = max(8, (w * max_star_y) // 360)

            for _ in range(star_count):
                sx = rng.randint(4, max(4, w - 5))
                sy = rng.randint(4, max(4, max_star_y - 3))
                brightness = rng.uniform(0.7, 1.0)
                alpha = min(255, int(star_alpha * brightness))
                star_color = (255, 250, 224, alpha)
                star_layer.set_at((sx, sy), star_color)
                if brightness > 0.85 and sx + 1 < w and sy + 1 < max_star_y:
                    star_layer.set_at((sx + 1, sy), (255, 250, 224, alpha // 2))

            sky_surf.blit(star_layer, (0, 0))

        return sky_surf

    def refresh(self) -> None:
        """Recomputes window skies, ambient lightmap, and scattered glows once per minute."""
        now = datetime.now()
        minute_of_day = now.hour * 60 + now.minute

        if (
            minute_of_day == self._cached_lighting_minute
            and len(self._cached_sky_surfs) == len(self.windows)
        ):
            return

        self._cached_lighting_minute = minute_of_day
        hour_float = now.hour + (now.minute / 60.0)
        sky_top, sky_bottom, star_alpha, room_tint, window_glow_color, glow_strength = (
            self._sample_day_night_lighting(hour_float)
        )

        # Allow any map (e.g., caves or basements) to specify a static 'ambient_tint' override
        if "ambient_tint" in self.map_properties:
            room_tint = parse_color_property(
                self.map_properties["ambient_tint"], default=room_tint
            )

        self._cached_room_tint = room_tint
        self._ambient_light_surf.fill(room_tint)
        self._cached_glow_surf.fill((0, 0, 0))
        self._has_active_glow = False

        # 1. Build window sky gradients & permeate soft window light across the room
        self._cached_sky_surfs = []
        for rect in self.windows:
            self._cached_sky_surfs.append(
                (rect, self._build_window_sky_surface(rect, sky_top, sky_bottom, star_alpha))
            )

            lift_color = _lerp_rgb(room_tint, (238, 244, 255), 0.65 * glow_strength)
            permeate_lift = self._build_window_permeation_sprite(
                rect, lift_color, scale=1.0
            )
            self._ambient_light_surf.blit(
                permeate_lift, (0, 0), special_flags=pygame.BLEND_MAX
            )

            permeate_bloom = self._build_window_permeation_sprite(
                rect, window_glow_color, scale=0.14 * glow_strength
            )
            self._cached_glow_surf.blit(
                permeate_bloom, (0, 0), special_flags=pygame.BLEND_ADD
            )
            self._has_active_glow = True

        # 2. Emit broad, warm, scattered light from all 'light' class objects
        for light in self.lights:
            diam = max(24, int(round(light.radius * 2.0)))
            lx = light.rect.centerx - (diam // 2)
            ly = light.rect.centery - (diam // 2)

            pool_strength = min(0.85, (0.45 + (light.level - 1.0) * 0.08) * light.intensity)
            pool_target = _lerp_rgb(room_tint, (255, 244, 224), pool_strength)
            pool_sprite = self._create_radial_sprite(diam, diam, pool_target, scale=1.0)
            self._ambient_light_surf.blit(
                pool_sprite, (lx, ly), special_flags=pygame.BLEND_MAX
            )

            level_spread_gain = 1.0 + (light.level - 1.0) * 0.28
            scatter_scale = min(
                0.28,
                (0.065 + 0.045 * glow_strength) * level_spread_gain * light.intensity,
            )
            scatter_sprite = self._create_radial_sprite(
                diam, diam, light.color, scale=scatter_scale
            )
            self._cached_glow_surf.blit(
                scatter_sprite, (lx, ly), special_flags=pygame.BLEND_ADD
            )
            self._has_active_glow = True

    def render_window_skies(self, target: pygame.Surface, ox: int, oy: int) -> None:
        for win_rect, sky_surf in self._cached_sky_surfs:
            target.blit(sky_surf, (win_rect.x - ox, win_rect.y - oy))

    def apply_lighting(self, target: pygame.Surface, ox: int, oy: int) -> None:
        if self.map_properties.get("disable_day_night_tint", False):
            return

        if self._cached_room_tint != (255, 255, 255):
            target.blit(
                self._ambient_light_surf,
                (-ox, -oy),
                special_flags=pygame.BLEND_MULT,
            )
        if self._has_active_glow:
            target.blit(
                self._cached_glow_surf,
                (-ox, -oy),
                special_flags=pygame.BLEND_ADD,
            )