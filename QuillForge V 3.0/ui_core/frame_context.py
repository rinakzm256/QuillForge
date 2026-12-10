"""Single-pass rendering context bridging 320x180 virtual space and screen space."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional, Tuple

import pygame

from ui_core.font_cache import (
    FontCache,
    fit_text,
    fit_trailing_text,
    get_font_cache,
    wrap_text,
)

__all__ = [
    "VIRTUAL_WIDTH",
    "VIRTUAL_HEIGHT",
    "ColorRGB",
    "ColorRGBA",
    "FrameContext",
    "FontCache",
    "get_font_cache",
    "fit_text",
    "fit_trailing_text",
    "wrap_text",
]

VIRTUAL_WIDTH: int = 320
VIRTUAL_HEIGHT: int = 180

ColorRGB = Tuple[int, int, int]
ColorRGBA = Tuple[int, int, int, int]


@dataclass(frozen=True)
class FrameContext:
    """Immutable per-frame rendering context for single-pass UI compositing.

    Carries the destination surface (``target``), an optional 320x180 pixel-art
    buffer (``virtual_surface``), viewport projection parameters, and the current
    virtual cursor position for hover hit-testing.
    """

    target: pygame.Surface
    scale: float = 1.0
    offset: Tuple[int, int] = (0, 0)
    mouse_pos: Tuple[int, int] = (0, 0)
    high_res: bool = True
    virtual_surface: Optional[pygame.Surface] = None

    @classmethod
    def for_screen(
        cls,
        target: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
        virtual_surface: Optional[pygame.Surface] = None,
    ) -> FrameContext:
        """Creates a native-resolution projection context for the main render pass."""
        return cls(
            target=target,
            scale=scale,
            offset=offset,
            mouse_pos=virtual_mouse_pos,
            high_res=True,
            virtual_surface=virtual_surface,
        )

    @classmethod
    def for_fallback(
        cls,
        target: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> FrameContext:
        """Creates a 1:1 320x180 fallback context for standalone surface rendering."""
        return cls(
            target=target,
            scale=1.0,
            offset=(0, 0),
            mouse_pos=virtual_mouse_pos,
            high_res=False,
            virtual_surface=target,
        )

    @property
    def antialias(self) -> bool:
        """Whether font rendering should smooth glyph edges."""
        return self.high_res

    @property
    def pixel_y_nudge(self) -> int:
        """Vertical baseline offset (+1 px) for Pygame's built-in low-res font."""
        return 0 if self.high_res else 1

    @property
    def border_w(self) -> int:
        """Scaled stroke width in pixels for card frames and button outlines."""
        return max(1, int(0.45 * self.scale)) if self.high_res else 1

    @property
    def divider_w(self) -> int:
        """Scaled stroke width in pixels for horizontal section dividers."""
        return max(1, int(0.35 * self.scale)) if self.high_res else 1

    @property
    def outer_radius(self) -> int:
        """Scaled corner radius in pixels for primary modal containers."""
        return max(4, int(1.5 * self.scale)) if self.high_res else 3

    @property
    def inner_radius(self) -> int:
        """Scaled corner radius in pixels for nested borders, pills, and inputs."""
        return max(3, int(1.0 * self.scale)) if self.high_res else 2

    @property
    def ox(self) -> int:
        """Horizontal screen-space viewport origin in pixels."""
        return self.offset[0]

    @property
    def oy(self) -> int:
        """Vertical screen-space viewport origin in pixels."""
        return self.offset[1]
    

    def sx(self, vx: float) -> int:
        """Projects a virtual X coordinate into target screen X space."""
        return self.offset[0] + int(round(vx * self.scale))

    def sy(self, vy: float) -> int:
        """Projects a virtual Y coordinate into target screen Y space."""
        return self.offset[1] + int(round(vy * self.scale))

    def sw(self, vw: float) -> int:
        """Scales a virtual horizontal distance or width into screen pixels."""
        return int(round(vw * self.scale))

    def sh(self, vh: float) -> int:
        """Scales a virtual vertical distance or height into screen pixels."""
        return int(round(vh * self.scale))

    def project_rect(self, rect: pygame.Rect) -> pygame.Rect:
        """Projects a 320x180 virtual rectangle onto target screen coordinates."""
        if not self.high_res:
            return rect.copy()
        ox, oy = self.offset
        return pygame.Rect(
            ox + int(rect.x * self.scale),
            oy + int(rect.y * self.scale),
            int(rect.width * self.scale),
            int(rect.height * self.scale),
        )

    def to_screen(self, rect: pygame.Rect) -> pygame.Rect:
        """Alias for ``project_rect`` matching the 3.0 blueprint naming."""
        return self.project_rect(rect)