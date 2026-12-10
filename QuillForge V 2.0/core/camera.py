"""2D viewport camera system for world-space tracking and coordinate projection.

Single Responsibility:
    Tracks a target position in world space using frame-by-frame linear
    interpolation (lerp), clamps camera scrolling within active room boundaries,
    and translates world-space coordinates/rectangles into viewport screen space.

Architecture & Coupling:
    - Completely decoupled from ``WorldEngine``, entities, and ``EventBus``
      (emits and listens to zero events) to prevent circular imports.
    - Receives viewport dimensions from ``ViewportManager`` / ``WorldEngine`` and
      room dimensions when maps load.

Dependencies:
    - pygame
"""

import pygame


class Camera:
    """Decoupled 2D camera supporting smooth tracking and boundary clamping.

    Maintains a top-left ``offset`` vector representing where the viewport sits
    inside the larger game world. Rendering routines subtract this offset from
    world entities to project them onto the virtual screen surface.

    Attributes:
        viewport_size (pygame.Vector2): Active virtual screen dimensions (width, height).
        offset (pygame.Vector2): Current smoothed top-left camera position in world space.
        target_offset (pygame.Vector2): Reserved target offset vector.
        bounds (pygame.Rect): Total playable/renderable world dimensions used to clamp panning.
        smoothness (float): Linear interpolation factor in ``(0.0, 1.0]``. Lower values
            produce heavier camera lag; ``1.0`` snaps immediately to the target.
    """

    # ==========================================================================
    # INITIALIZATION & CONFIGURATION
    # ==========================================================================

    def __init__(
        self, viewport_width: int = 640, viewport_height: int = 360
    ) -> None:
        """Initializes the camera with default viewport dimensions and zero offset.

        Args:
            viewport_width: Width of the virtual render surface in pixels. Defaults to 640.
            viewport_height: Height of the virtual render surface in pixels. Defaults to 360.
        """
        self.viewport_size = pygame.Vector2(viewport_width, viewport_height)
        self.offset = pygame.Vector2(0, 0)
        self.target_offset = pygame.Vector2(0, 0)
        # Default world bounds match the viewport so the camera stays locked at (0, 0)
        # until a larger map explicitly expands bounds via set_bounds().
        self.bounds = pygame.Rect(0, 0, viewport_width, viewport_height)
        self.smoothness = 0.1  # Lerp weight per frame (1.0 = instant tracking)

    def set_viewport_size(self, width: int, height: int) -> None:
        """Updates the internal viewport dimensions used for centering and clamping.

        Args:
            width: New virtual viewport width in pixels.
            height: New virtual viewport height in pixels.
        """
        self.viewport_size.x = width
        self.viewport_size.y = height

    def set_bounds(self, width: int, height: int) -> None:
        """Defines the outer world-space limits for camera panning.

        Args:
            width: Total width of the active room or map in pixels.
            height: Total height of the active room or map in pixels.
        """
        self.bounds.width = width
        self.bounds.height = height

    # ==========================================================================
    # SIMULATION UPDATE
    # ==========================================================================

    def update(self, target_pos: tuple[float, float] | pygame.Vector2) -> None:
        """Smoothly pans the camera toward a target world position within map bounds.

        Args:
            target_pos: World-space ``(x, y)`` coordinate tuple or ``pygame.Vector2``
                to keep centered in the viewport (typically the player's anchor point).
        """
        # Support both raw coordinate tuples and pygame.Vector2 instances seamlessly
        tx = target_pos[0] if isinstance(target_pos, tuple) else target_pos.x
        ty = target_pos[1] if isinstance(target_pos, tuple) else target_pos.y

        # Offset by half the viewport dimensions so target_pos sits at screen center
        # rather than the top-left corner.
        ideal_x = tx - (self.viewport_size.x / 2.0)
        ideal_y = ty - (self.viewport_size.y / 2.0)

        # Guard with max(0.0, ...) in case a room is smaller than the virtual viewport;
        # without this floor, max_x/max_y would go negative and invert clamping.
        max_x = max(0.0, float(self.bounds.width - self.viewport_size.x))
        max_y = max(0.0, float(self.bounds.height - self.viewport_size.y))

        clamped_x = max(0.0, min(ideal_x, max_x))
        clamped_y = max(0.0, min(ideal_y, max_y))

        # Frame-rate-coupled linear interpolation (lerp) for smooth camera trailing
        self.offset.x += (clamped_x - self.offset.x) * self.smoothness
        self.offset.y += (clamped_y - self.offset.y) * self.smoothness

    # ==========================================================================
    # COORDINATE TRANSFORMATION
    # ==========================================================================

    def apply_rect(self, rect: pygame.Rect) -> pygame.Rect:
        """Translates a world-space rectangle into viewport screen-space coordinates.

        Args:
            rect: Axis-aligned bounding box in world coordinates.

        Returns:
            A new ``pygame.Rect`` shifted by the negated integer camera offset,
            preventing sub-pixel jitter on pixel-art surfaces.
        """
        return rect.move(-int(self.offset.x), -int(self.offset.y))

    def apply_pos(
        self, pos: tuple[float, float] | pygame.Vector2
    ) -> tuple[int, int]:
        """Translates a world-space point into integer viewport screen-space coordinates.

        Args:
            pos: World-space ``(x, y)`` tuple or ``pygame.Vector2``.

        Returns:
            Integer ``(x, y)`` pixel coordinates relative to the viewport's top-left corner.
        """
        px = pos[0] if isinstance(pos, tuple) else pos.x
        py = pos[1] if isinstance(pos, tuple) else pos.y
        # Truncate to whole pixels so sprites snap cleanly to the virtual pixel grid
        return int(px - self.offset.x), int(py - self.offset.y)