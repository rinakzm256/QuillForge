"""Real-time 24-hour window sky and ambient/additive room lighting coordinator."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import pygame

from engine.world.light_maps import LightMapGenerator
from engine.world.lighting_math import (
    RGB,
    lerp_rgb,
    parse_color_property,
    sample_day_night_lighting,
)


class LightSource:
    """Represents a point/area light emitter parsed from a 'light' map object."""

    def __init__(
        self,
        rect: pygame.Rect,
        color: RGB = (255, 214, 152),
        level: float = 1.0,
        radius: Optional[float] = None,
        intensity: float = 1.0,
    ) -> None:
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
    """Maintains per-minute cached window skies, ambient tint maps, and additive glows."""

    def __init__(
        self,
        pixel_width: int,
        pixel_height: int,
        windows: List[pygame.Rect],
        lights: List[LightSource],
        map_properties: Optional[Dict[str, Any]] = None,
    ) -> None:
        self.pixel_width = pixel_width
        self.pixel_height = pixel_height
        self.windows = windows
        self.lights = lights
        self.map_properties: Dict[str, Any] = map_properties or {}

        self._generator = LightMapGenerator(pixel_width, pixel_height)
        self._cached_lighting_minute: int = -1
        self._cached_sky_surfs: List[Tuple[pygame.Rect, pygame.Surface]] = []
        self._cached_room_tint: RGB = (255, 255, 255)
        self._has_active_glow: bool = False
        self._ambient_light_surf = pygame.Surface((self.pixel_width, self.pixel_height))
        self._cached_glow_surf = pygame.Surface((self.pixel_width, self.pixel_height))

    def invalidate_cache(self) -> None:
        """Forces lightmaps and window skies to rebuild on the next refresh()."""
        self._cached_lighting_minute = -1

    def refresh(self) -> None:
        """Rebuilds window skies and room lightmaps whenever the system minute changes."""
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
            sample_day_night_lighting(hour_float)
        )

        # Allow interiors (e.g., basements or caves) to override dynamic time tinting.
        if "ambient_tint" in self.map_properties:
            room_tint = parse_color_property(
                self.map_properties["ambient_tint"], default=room_tint
            )

        self._cached_room_tint = room_tint
        self._ambient_light_surf.fill(room_tint)
        self._cached_glow_surf.fill((0, 0, 0))
        self._has_active_glow = False

        # 1. Build window sky gradients and soft window light permeation into the room.
        self._cached_sky_surfs = []
        for rect in self.windows:
            self._cached_sky_surfs.append(
                (
                    rect,
                    self._generator.build_window_sky_surface(
                        rect, sky_top, sky_bottom, star_alpha
                    ),
                )
            )

            lift_color = lerp_rgb(room_tint, (238, 244, 255), 0.65 * glow_strength)
            permeate_lift = self._generator.build_window_permeation_sprite(
                rect, lift_color, scale=1.0
            )
            self._ambient_light_surf.blit(
                permeate_lift, (0, 0), special_flags=pygame.BLEND_MAX
            )

            permeate_bloom = self._generator.build_window_permeation_sprite(
                rect, window_glow_color, scale=0.14 * glow_strength
            )
            self._cached_glow_surf.blit(
                permeate_bloom, (0, 0), special_flags=pygame.BLEND_ADD
            )
            self._has_active_glow = True

        # 2. Composite ambient lift pools and additive warm glows for each LightSource.
        for light in self.lights:
            diam = max(24, int(round(light.radius * 2.0)))
            lx = light.rect.centerx - (diam // 2)
            ly = light.rect.centery - (diam // 2)

            pool_strength = min(0.85, (0.45 + (light.level - 1.0) * 0.08) * light.intensity)
            pool_target = lerp_rgb(room_tint, (255, 244, 224), pool_strength)
            pool_sprite = self._generator.create_radial_sprite(
                diam, diam, pool_target, scale=1.0
            )
            self._ambient_light_surf.blit(
                pool_sprite, (lx, ly), special_flags=pygame.BLEND_MAX
            )

            level_spread_gain = 1.0 + (light.level - 1.0) * 0.28
            scatter_scale = min(
                0.28,
                (0.065 + 0.045 * glow_strength) * level_spread_gain * light.intensity,
            )
            scatter_sprite = self._generator.create_radial_sprite(
                diam, diam, light.color, scale=scatter_scale
            )
            self._cached_glow_surf.blit(
                scatter_sprite, (lx, ly), special_flags=pygame.BLEND_ADD
            )
            self._has_active_glow = True

    def render_window_skies(self, target: pygame.Surface, ox: int, oy: int) -> None:
        """Blits cached sky gradients behind transparent window cutouts."""
        for win_rect, sky_surf in self._cached_sky_surfs:
            target.blit(sky_surf, (win_rect.x - ox, win_rect.y - oy))

    def apply_lighting(self, target: pygame.Surface, ox: int, oy: int) -> None:
        """Applies multiplicative ambient tinting and additive light glows to target."""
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