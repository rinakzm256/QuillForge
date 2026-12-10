"""Scale-bucketed and direct SysFont caching plus text measurement utilities."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Dict, List, Optional, Tuple

import pygame

if TYPE_CHECKING:
    from ui_core.frame_context import FrameContext

__all__ = [
    "FontCache",
    "get_font_cache",
    "fit_text",
    "fit_trailing_text",
    "wrap_text",
]


class FontCache:
    """Shared font cache supporting both semantic FrameContext roles and fixed SysFonts."""

    def __init__(self) -> None:
        """Initializes Pygame's font module and preloads 320x180 fallback bitmap fonts."""
        pygame.font.init()
        self._cached_bucket: int = -1
        self._last_scale: float = 1.0
        self._hr_fonts: Dict[str, pygame.font.Font] = {}
        self._sys_fonts: Dict[Tuple[str, int, bool, bool], pygame.font.Font] = {}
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
        """Most recent scale factor passed to ``ensure_scale``."""
        return self._last_scale

    def ensure_scale(self, scale: float) -> bool:
        """Ensures high-res system fonts are built for ``scale``."""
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

    def sys(
        self,
        family: str,
        size: int,
        bold: bool = False,
        italic: bool = False,
    ) -> pygame.font.Font:
        """Returns a cached fixed-size ``pygame.font.SysFont`` instance."""
        key = (str(family), max(1, int(size)), bool(bold), bool(italic))
        cached = self._sys_fonts.get(key)
        if cached is None:
            cached = pygame.font.SysFont(key[0], key[1], bold=key[2], italic=key[3])
            self._sys_fonts[key] = cached
        return cached

    def get(
        self,
        role_or_family: str,
        ctx_or_size: Any,
        *,
        bold: bool = False,
        italic: bool = False,
    ) -> pygame.font.Font:
        """Retrieves a font either by ``(role, FrameContext)`` or ``(family, size, bold=...)``."""
        if isinstance(ctx_or_size, int):
            return self.sys(role_or_family, ctx_or_size, bold=bold, italic=italic)
        ctx: FrameContext = ctx_or_size
        if ctx.high_res:
            self.ensure_scale(ctx.scale)
            return self._hr_fonts[role_or_family]
        return self._fb_fonts[role_or_family]


_GLOBAL_FONT_CACHE: Optional[FontCache] = None


def get_font_cache() -> FontCache:
    """Returns the process-wide singleton ``FontCache``."""
    global _GLOBAL_FONT_CACHE
    if _GLOBAL_FONT_CACHE is None:
        _GLOBAL_FONT_CACHE = FontCache()
    return _GLOBAL_FONT_CACHE


def fit_text(
    text: str, font: pygame.font.Font, max_width: int, ellipsis: bool = True
) -> str:
    """Trims trailing characters so ``text`` fits within ``max_width`` pixels."""
    if font.size(text)[0] <= max_width:
        return text
    trimmed = text
    suffix = ".." if ellipsis else ""
    while len(trimmed) > 1 and font.size(trimmed + suffix)[0] > max_width:
        trimmed = trimmed[:-1]
    return trimmed + suffix


def fit_trailing_text(text: str, font: pygame.font.Font, max_width: int) -> str:
    """Trims leading characters so the end of ``text`` stays visible."""
    if font.size(text)[0] <= max_width:
        return text
    trimmed = text
    while len(trimmed) > 1 and font.size(trimmed)[0] > max_width:
        trimmed = trimmed[1:]
    return trimmed


def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> List[str]:
    """Word-wraps ``text`` on space boundaries to fit within ``max_width`` pixels."""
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