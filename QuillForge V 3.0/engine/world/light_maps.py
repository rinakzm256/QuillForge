"""Offscreen light sprite, window permeation wash, and starry sky surface builders."""

from __future__ import annotations

import math
import random
from typing import List

import pygame

from engine.world.lighting_math import RGB, lerp_rgb


class LightMapGenerator:
    """Synthesizes reusable radial light sprites, window washes, and sky gradients."""

    def __init__(
        self,
        pixel_width: int,
        pixel_height: int,
        falloff_size: int = 64,
    ) -> None:
        self.pixel_width = pixel_width
        self.pixel_height = pixel_height
        self._falloff_size = falloff_size
        self._radial_falloff: List[List[float]] = self._precompute_radial_falloff(
            falloff_size
        )

    @staticmethod
    def _precompute_radial_falloff(size: int) -> List[List[float]]:
        """Precomputes a smooth cosine-squared radial scatter table in [0.0, 1.0]."""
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
                    weight = 0.5 * (1.0 + math.cos(math.pi * dist))
                    row.append(weight ** 1.15)
            grid.append(row)
        return grid

    def create_radial_sprite(
        self,
        width: int,
        height: int,
        color: RGB,
        scale: float = 1.0,
    ) -> pygame.Surface:
        """Builds an elliptical RGB light sprite scaled from the radial falloff grid."""
        size = self._falloff_size
        base = pygame.Surface((size, size))
        r_base = color[0] * scale
        g_base = color[1] * scale
        b_base = color[2] * scale

        for y in range(size):
            row = self._radial_falloff[y]
            for x in range(size):
                weight = row[x]
                if weight > 0.0:
                    base.set_at(
                        (x, y),
                        (
                            min(255, int(r_base * weight)),
                            min(255, int(g_base * weight)),
                            min(255, int(b_base * weight)),
                        ),
                    )

        target_w = max(2, int(round(width)))
        target_h = max(2, int(round(height)))
        return pygame.transform.smoothscale(base, (target_w, target_h))

    def build_window_permeation_sprite(
        self,
        win_rect: pygame.Rect,
        color: RGB,
        scale: float = 1.0,
    ) -> pygame.Surface:
        """Builds a feathered light wash streaming from a window onto the room floor."""
        grid_w = max(16, self.pixel_width // 2)
        grid_h = max(16, self.pixel_height // 2)
        low_surf = pygame.Surface((grid_w, grid_h))

        sill_y = float(win_rect.bottom)
        start_y = float(win_rect.centery)
        end_y = float(self.pixel_height)
        span_y = max(1.0, end_y - sill_y)
        ramp_in_span = max(1.0, sill_y - start_y)

        # Angle light slightly toward the room's horizontal center.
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

                weight = v_weight * h_weight
                if weight > 0.002:
                    low_surf.set_at(
                        (gx, gy),
                        (
                            min(255, int(r_base * weight)),
                            min(255, int(g_base * weight)),
                            min(255, int(b_base * weight)),
                        ),
                    )

        return pygame.transform.smoothscale(low_surf, (self.pixel_width, self.pixel_height))

    @staticmethod
    def build_window_sky_surface(
        rect: pygame.Rect,
        sky_top: RGB,
        sky_bottom: RGB,
        star_alpha: int,
    ) -> pygame.Surface:
        """Builds a vertical sky gradient surface with deterministic pixel stars at night."""
        width = max(1, rect.width)
        height = max(1, rect.height)

        strip = pygame.Surface((1, height))
        denom = max(1, height - 1)
        for y in range(height):
            strip.set_at((0, y), lerp_rgb(sky_top, sky_bottom, y / denom))

        sky_surf = pygame.transform.scale(strip, (width, height))

        if star_alpha > 0:
            rng = random.Random((rect.x * 73856093) ^ (rect.y * 19349663))
            star_layer = pygame.Surface((width, height), pygame.SRCALPHA)
            max_star_y = max(6, int(height * 0.65))
            star_count = max(8, (width * max_star_y) // 360)

            for _ in range(star_count):
                sx = rng.randint(4, max(4, width - 5))
                sy = rng.randint(4, max(4, max_star_y - 3))
                brightness = rng.uniform(0.7, 1.0)
                alpha = min(255, int(star_alpha * brightness))
                star_layer.set_at((sx, sy), (255, 250, 224, alpha))
                if brightness > 0.85 and sx + 1 < width and sy + 1 < max_star_y:
                    star_layer.set_at((sx + 1, sy), (255, 250, 224, alpha // 2))

            sky_surf.blit(star_layer, (0, 0))

        return sky_surf