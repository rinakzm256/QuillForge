"""2D world-space camera with smooth tracking and boundary clamping."""

from __future__ import annotations

from typing import Optional, Tuple, Union

import pygame

PointLike = Union[Tuple[float, float], pygame.Vector2]


class Camera:
    """Tracks a world-space target while keeping the viewport inside room bounds."""

    def __init__(self, viewport_width: int = 640, viewport_height: int = 360) -> None:
        self.viewport_size = pygame.Vector2(viewport_width, viewport_height)
        self.offset = pygame.Vector2(0.0, 0.0)
        # Default bounds match the viewport so the camera stays pinned at (0, 0)
        # until a larger map expands bounds via set_bounds().
        self.bounds = pygame.Rect(0, 0, viewport_width, viewport_height)
        self.smoothness = 0.1  # Per-frame lerp factor at 60 FPS (1.0 = instant snap)

    def set_viewport_size(self, width: int, height: int) -> None:
        """Updates the virtual viewport dimensions used for centering and clamping."""
        self.viewport_size.x = float(width)
        self.viewport_size.y = float(height)

    def set_bounds(self, width: int, height: int) -> None:
        """Sets the outer world-space dimensions used to clamp camera scrolling."""
        self.bounds.width = width
        self.bounds.height = height

    def _compute_clamped_target(self, target_pos: PointLike) -> Tuple[float, float]:
        """Computes the ideal top-left camera offset clamped within room bounds."""
        tx = target_pos[0] if isinstance(target_pos, tuple) else target_pos.x
        ty = target_pos[1] if isinstance(target_pos, tuple) else target_pos.y

        ideal_x = tx - (self.viewport_size.x / 2.0)
        ideal_y = ty - (self.viewport_size.y / 2.0)

        # Floor max bounds at 0.0 so rooms smaller than the viewport do not invert clamping.
        max_x = max(0.0, float(self.bounds.width - self.viewport_size.x))
        max_y = max(0.0, float(self.bounds.height - self.viewport_size.y))

        clamped_x = max(0.0, min(ideal_x, max_x))
        clamped_y = max(0.0, min(ideal_y, max_y))
        return clamped_x, clamped_y

    def snap_to(self, target_pos: PointLike) -> None:
        """Immediately centers the camera on target_pos without interpolation."""
        clamped_x, clamped_y = self._compute_clamped_target(target_pos)
        self.offset.x = clamped_x
        self.offset.y = clamped_y

    def update(self, target_pos: PointLike, dt: Optional[float] = None) -> None:
        """Smoothly pans the camera toward target_pos within map bounds.

        Args:
            target_pos: World-space coordinate to keep centered in the viewport.
            dt: Optional delta time in seconds. When provided, applies frame-rate-
                independent exponential smoothing calibrated to a 60 FPS baseline.
        """
        clamped_x, clamped_y = self._compute_clamped_target(target_pos)

        if dt is not None:
            alpha = 1.0 - (1.0 - self.smoothness) ** (dt * 60.0)
        else:
            alpha = self.smoothness

        self.offset.x += (clamped_x - self.offset.x) * alpha
        self.offset.y += (clamped_y - self.offset.y) * alpha

    def apply_rect(self, rect: pygame.Rect) -> pygame.Rect:
        """Projects a world-space rectangle into integer viewport screen coordinates."""
        return rect.move(-int(self.offset.x), -int(self.offset.y))

    def apply_pos(self, pos: PointLike) -> Tuple[int, int]:
        """Projects a world-space point into integer viewport screen coordinates."""
        px = pos[0] if isinstance(pos, tuple) else pos.x
        py = pos[1] if isinstance(pos, tuple) else pos.y
        return int(px - self.offset.x), int(py - self.offset.y)