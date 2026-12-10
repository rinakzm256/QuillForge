"""Resolution scaling and bidirectional virtual-to-screen coordinate projection.

Handles nearest-neighbor upscaling of low-resolution pixel-art canvases onto the
physical display window with aspect-ratio-preserving letterboxing/pillarboxing,
and provides coordinate helpers for translating between window space and virtual
canvas space.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple

import pygame


@dataclass(frozen=True)
class ViewportProjection:
    """Computed scale factor and screen-space bounds for a virtual canvas."""

    scale: float
    offset: Tuple[int, int]
    scaled_size: Tuple[int, int]


class ViewportManager:
    """Projects low-resolution virtual surfaces onto the physical display window."""

    def __init__(self, display_width: int = 1280, display_height: int = 720) -> None:
        self.display_width = display_width
        self.display_height = display_height

    def update_display_size(self, width: int, height: int) -> None:
        """Updates stored window dimensions after a resize or fullscreen toggle."""
        self.display_width = max(1, width)
        self.display_height = max(1, height)

    def get_projection(self, virtual_size: Tuple[int, int]) -> ViewportProjection:
        """Computes the uniform scale and centering offset for a virtual resolution."""
        vw, vh = max(1, virtual_size[0]), max(1, virtual_size[1])
        # Constrain by the tighter axis so the entire virtual frame fits without cropping.
        scale = max(min(self.display_width / vw, self.display_height / vh), 1e-6)
        scaled_w = max(1, int(vw * scale))
        scaled_h = max(1, int(vh * scale))

        offset_x = (self.display_width - scaled_w) // 2
        offset_y = (self.display_height - scaled_h) // 2

        return ViewportProjection(
            scale=scale,
            offset=(offset_x, offset_y),
            scaled_size=(scaled_w, scaled_h),
        )

    def render_to_screen(
        self,
        virtual_surface: pygame.Surface,
        target_surface: pygame.Surface,
    ) -> ViewportProjection:
        """Upscales and centers a virtual surface onto the display using nearest-neighbor."""
        projection = self.get_projection(virtual_surface.get_size())
        scaled_surface = pygame.transform.scale(virtual_surface, projection.scaled_size)

        target_surface.fill((0, 0, 0))
        target_surface.blit(scaled_surface, projection.offset)
        return projection

    def screen_to_virtual_pos(
        self,
        screen_pos: Tuple[int, int],
        virtual_size: Tuple[int, int],
    ) -> Tuple[int, int]:
        """Converts physical window cursor coordinates into virtual canvas pixels."""
        projection = self.get_projection(virtual_size)
        ox, oy = projection.offset
        sx, sy = screen_pos

        vx = int((sx - ox) / projection.scale)
        vy = int((sy - oy) / projection.scale)
        return (vx, vy)

    def virtual_to_screen_pos(
        self,
        virtual_pos: Tuple[float, float],
        virtual_size: Tuple[int, int],
    ) -> Tuple[int, int]:
        """Converts virtual canvas coordinates into physical window pixels."""
        projection = self.get_projection(virtual_size)
        ox, oy = projection.offset
        vx, vy = virtual_pos

        sx = int(ox + vx * projection.scale)
        sy = int(oy + vy * projection.scale)
        return (sx, sy)

    def virtual_to_screen_rect(
        self,
        virtual_rect: pygame.Rect,
        virtual_size: Tuple[int, int],
    ) -> pygame.Rect:
        """Projects a rectangle from virtual canvas space into physical window pixels."""
        projection = self.get_projection(virtual_size)
        ox, oy = projection.offset

        return pygame.Rect(
            int(ox + virtual_rect.x * projection.scale),
            int(oy + virtual_rect.y * projection.scale),
            int(virtual_rect.width * projection.scale),
            int(virtual_rect.height * projection.scale),
        )