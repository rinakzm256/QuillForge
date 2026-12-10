"""Dual-pass coordinate projection, scale-bucketed font caching, and text utilities.

TerminalOS renders in two passes:
    * **Pass 1 (Fallback / Native 320x180 Surface):** Renders onto a 320x180 pixel-art
      virtual surface using non-antialiased bitmap fonts (`pygame.font.Font(None, 9/10)`).
    * **Pass 2 (High-Resolution Overlay):** Projects 320x180 virtual coordinates onto
      the native monitor surface at `scale` and `offset`, rendering crisp antialiased
      system typography (`SysFont`) at 1:1 display pixel density.

`RenderContext` and `TerminalFontCache` unify both passes so views and modals can
share a single layout implementation without duplicating scaling math or font caches.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

import pygame

__all__ = [
    "VIRTUAL_WIDTH",
    "VIRTUAL_HEIGHT",
    "CRT_GLASS_RECT",
    "ColorRGB",
    "ColorRGBA",
    "RenderContext",
    "TerminalFontCache",
    "get_font_cache",
    "fit_text",
    "fit_trailing_text",
    "wrap_text",
]

#: Native logical width (in virtual pixels) of the CRT terminal viewport.
VIRTUAL_WIDTH: int = 320

#: Native logical height (in virtual pixels) of the CRT terminal viewport.
VIRTUAL_HEIGHT: int = 180

#: Playable interior glass bounds inside the 320x180 CRT bezel (x: 28..292, y: 24..156).
CRT_GLASS_RECT: pygame.Rect = pygame.Rect(28, 24, 264, 132)

#: 3-channel RGB color tuple `(red, green, blue)` with values in `0..255`.
ColorRGB = Tuple[int, int, int]

#: 4-channel RGBA color tuple `(red, green, blue, alpha)` with values in `0..255`.
ColorRGBA = Tuple[int, int, int, int]


@dataclass(frozen=True)
class RenderContext:
    """Immutable projection context bridging 320x180 virtual space and screen space.

    Attributes:
        scale: Uniform scaling factor mapping 320x180 virtual units to screen pixels.
        offset: Top-left `(x, y)` origin (in screen pixels) of the letterboxed CRT area.
        mouse_pos: Cursor coordinates `(mx, my)` in 320x180 virtual space for hit-testing.
        high_res: `True` for Pass 2 native overlay rendering; `False` for Pass 1 fallback.
    """

    scale: float = 1.0
    offset: Tuple[int, int] = (0, 0)
    mouse_pos: Tuple[int, int] = (0, 0)
    high_res: bool = True

    @classmethod
    def for_high_res(
        cls,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
    ) -> RenderContext:
        """Creates a Pass 2 high-resolution projection context.

        Args:
            virtual_mouse_pos: Cursor position in 320x180 virtual coordinates.
            scale: Uniform multiplier from 320x180 virtual space to monitor resolution.
            offset: Top-left `(x, y)` destination offset of the CRT viewport on screen.

        Returns:
            Configured high-resolution `RenderContext`.
        """
        return cls(scale=scale, offset=offset, mouse_pos=virtual_mouse_pos, high_res=True)

    @classmethod
    def for_fallback(cls, virtual_mouse_pos: Tuple[int, int] = (0, 0)) -> RenderContext:
        """Creates a Pass 1 1:1 native 320x180 fallback rendering context.

        Args:
            virtual_mouse_pos: Cursor position in 320x180 virtual coordinates.

        Returns:
            `RenderContext` configured with `scale=1.0`, `offset=(0, 0)`, `high_res=False`.
        """
        return cls(scale=1.0, offset=(0, 0), mouse_pos=virtual_mouse_pos, high_res=False)

    @property
    def antialias(self) -> bool:
        """Whether `pygame.font.Font.render` should smooth glyph edges."""
        return self.high_res

    @property
    def pixel_y_nudge(self) -> int:
        """Vertical baseline offset (`+1` px) for Pygame's built-in low-res pixel font."""
        return 0 if self.high_res else 1

    @property
    def border_w(self) -> int:
        """Scaled stroke width (in pixels) for outer/inner frames and button outlines."""
        return max(1, int(0.45 * self.scale)) if self.high_res else 1

    @property
    def divider_w(self) -> int:
        """Scaled stroke width (in pixels) for subtle horizontal section dividers."""
        return max(1, int(0.35 * self.scale)) if self.high_res else 1

    @property
    def outer_radius(self) -> int:
        """Scaled corner radius (in pixels) for primary modal containers."""
        return max(4, int(1.5 * self.scale)) if self.high_res else 3

    @property
    def inner_radius(self) -> int:
        """Scaled corner radius (in pixels) for nested borders, pills, and input fields."""
        return max(3, int(1.0 * self.scale)) if self.high_res else 2

    def sx(self, vx: float) -> int:
        """Projects a virtual X coordinate into native screen X space."""
        return self.offset[0] + int(round(vx * self.scale))

    def sy(self, vy: float) -> int:
        """Projects a virtual Y coordinate into native screen Y space."""
        return self.offset[1] + int(round(vy * self.scale))

    def sw(self, vw: float) -> int:
        """Scales a virtual horizontal distance or width into native screen pixels."""
        return int(round(vw * self.scale))

    def sh(self, vh: float) -> int:
        """Scales a virtual vertical distance or height into native screen pixels."""
        return int(round(vh * self.scale))

    def project_rect(self, rect: pygame.Rect) -> pygame.Rect:
        """Projects a 320x180 virtual rectangle onto native screen surface space.

        Args:
            rect: Bounding box defined in 320x180 virtual coordinates.

        Returns:
            Projected `pygame.Rect` in target surface coordinates (or a copy of `rect`
            when `high_res` is `False`).
        """
        if not self.high_res:
            return rect.copy()
        ox, oy = self.offset
        return pygame.Rect(
            ox + int(rect.x * self.scale),
            oy + int(rect.y * self.scale),
            int(rect.width * self.scale),
            int(rect.height * self.scale),
        )


class TerminalFontCache:
    """Scale-bucketed `SysFont` registry with native 320x180 pixel-font fallbacks.

    Quantizes `scale` into `round(scale * 10)` integer buckets so continuous window
    resizing does not rebuild fonts every frame, while sharing a single font suite
    across all terminal views and modals.

    Semantic Font Roles:
        * `"title"`: Large bold header (`Trebuchet MS`, `4.1 * scale`, min `12px`).
        * `"heading"`: Modal/section title (`Trebuchet MS`, `3.8 * scale`, min `12px`).
        * `"bold"`: Emphasized UI values/counters (`Segoe UI` Bold, `3.5 * scale`, min `11px`).
        * `"body"`: Standard UI copy and list rows (`Segoe UI`, `3.4 * scale`, min `11px`).
        * `"serif"`: Manuscript/evaluation prose (`Georgia`, `3.7 * scale`, min `10px`).
        * `"small"`: Subheaders and metadata captions (`Segoe UI`, `3.1 * scale`, min `10px`).
        * `"tab"`: Compact button, chip, and badge labels (`Trebuchet MS` Bold, `3.2 * scale`, min `10px`).
    """

    def __init__(self) -> None:
        """Initializes Pygame's font module and preloads 320x180 fallback bitmap fonts."""
        pygame.font.init()
        self._cached_bucket: int = -1
        self._last_scale: float = 1.0
        self._hr_fonts: Dict[str, pygame.font.Font] = {}
        self._fb_fonts: Dict[str, pygame.font.Font] = {
            "title": pygame.font.Font(None, 10),
            "heading": pygame.font.Font(None, 10),
            "bold": pygame.font.Font(None, 9),
            "body": pygame.font.Font(None, 9),
            "serif": pygame.font.Font(None, 9),
            "small": pygame.font.Font(None, 9),
            "tab": pygame.font.Font(None, 9),
        }

    @property
    def last_scale(self) -> float:
        """Most recent scale factor passed to `ensure_scale`."""
        return self._last_scale

    def ensure_scale(self, scale: float) -> bool:
        """Ensures high-res system fonts are built for `scale`.

        Args:
            scale: Current virtual-to-screen scaling factor.

        Returns:
            `True` if `scale` changed since the previous call (useful for invalidating
            cached text-wrap layouts), `False` otherwise.
        """
        dirty = abs(self._last_scale - scale) > 1e-6
        self._last_scale = scale
        bucket = max(1, int(round(scale * 10)))

        if bucket == self._cached_bucket and self._hr_fonts:
            return dirty

        self._cached_bucket = bucket
        self._hr_fonts = {
            "title": pygame.font.SysFont("Trebuchet MS", max(12, int(round(4.1 * scale))), bold=True),
            "heading": pygame.font.SysFont("Trebuchet MS", max(12, int(round(3.8 * scale))), bold=True),
            "bold": pygame.font.SysFont("Segoe UI", max(11, int(round(3.5 * scale))), bold=True),
            "body": pygame.font.SysFont("Segoe UI", max(11, int(round(3.4 * scale)))),
            "serif": pygame.font.SysFont("Georgia", max(10, int(round(3.7 * scale)))),
            "small": pygame.font.SysFont("Segoe UI", max(10, int(round(3.1 * scale)))),
            "tab": pygame.font.SysFont("Trebuchet MS", max(10, int(round(3.2 * scale))), bold=True),
        }
        return True

    def get(self, role: str, ctx: RenderContext) -> pygame.font.Font:
        """Retrieves the `pygame.font.Font` matching `role` and `ctx`.

        Args:
            role: Semantic font key (`"title"`, `"heading"`, `"bold"`, `"body"`,
                `"serif"`, `"small"`, or `"tab"`).
            ctx: Active `RenderContext` selecting between high-res and fallback fonts.

        Returns:
            Ready-to-render `pygame.font.Font` instance.
        """
        if ctx.high_res:
            self.ensure_scale(ctx.scale)
            return self._hr_fonts[role]
        return self._fb_fonts[role]


_GLOBAL_FONT_CACHE: Optional[TerminalFontCache] = None


def get_font_cache() -> TerminalFontCache:
    """Returns the process-wide singleton `TerminalFontCache`."""
    global _GLOBAL_FONT_CACHE
    if _GLOBAL_FONT_CACHE is None:
        _GLOBAL_FONT_CACHE = TerminalFontCache()
    return _GLOBAL_FONT_CACHE


def fit_text(
    text: str, font: pygame.font.Font, max_width: int, ellipsis: bool = True
) -> str:
    """Trims trailing characters so `text` fits within `max_width` pixels.

    Args:
        text: Input string to measure and optionally truncate.
        font: `pygame.font.Font` used to compute rendered pixel width.
        max_width: Maximum allowed horizontal width in pixels.
        ellipsis: If `True`, appends `".."` when truncation occurs.

    Returns:
        Original `text` if it fits, otherwise a shortened string `<= max_width`.
    """
    if font.size(text)[0] <= max_width:
        return text
    trimmed = text
    suffix = ".." if ellipsis else ""
    while len(trimmed) > 1 and font.size(trimmed + suffix)[0] > max_width:
        trimmed = trimmed[:-1]
    return trimmed + suffix


def fit_trailing_text(text: str, font: pygame.font.Font, max_width: int) -> str:
    """Trims leading characters so the end of `text` (and caret) stays visible.

    Args:
        text: Input string (typically ending with a `"_"` cursor).
        font: `pygame.font.Font` used to measure rendered width.
        max_width: Maximum inner pixel width of the text field.

    Returns:
        A suffix of `text` whose rendered width is `<= max_width` pixels.
    """
    if font.size(text)[0] <= max_width:
        return text
    trimmed = text
    while len(trimmed) > 1 and font.size(trimmed)[0] > max_width:
        trimmed = trimmed[1:]
    return trimmed


def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> List[str]:
    """Word-wraps `text` on space boundaries to fit within `max_width` pixels.

    Args:
        text: Paragraph or description string to wrap.
        font: `pygame.font.Font` used to measure line widths.
        max_width: Maximum line width in pixels.

    Returns:
        Ordered list of wrapped line strings.
    """
    words = str(text or "").split(" ")
    lines: List[str] = []
    curr_line: List[str] = []
    for word in words:
        candidate = " ".join(curr_line + [word])
        if font.size(candidate)[0] <= max_width or not curr_line:
            curr_line.append(word)
        else:
            lines.append(" ".join(curr_line))
            curr_line = [word]
    if curr_line:
        lines.append(" ".join(curr_line))
    return lines