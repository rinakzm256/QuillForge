"""Single-pass FrameContext typography and layout coordinator for EditorView."""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Tuple

import pygame

from game.terminal.views.editor.paper_renderer import render_editor_paper
from game.terminal.views.editor.sidebar_renderer import render_editor_sidebar
from ui_core.font_cache import get_font_cache
from ui_core.frame_context import FrameContext

if TYPE_CHECKING:
    from game.terminal.views.editor.editor_view import EditorView

__all__ = ["EditorRenderer"]


class EditorRenderer:
    """Coordinates font-scale tracking and single-pass notebook + sidebar rendering."""

    def __init__(
        self,
        font: Optional[pygame.font.Font] = None,
        font_bold: Optional[pygame.font.Font] = None,
        font_title: Optional[pygame.font.Font] = None,
    ) -> None:
        pygame.font.init()
        self._font_cache = get_font_cache()

        # Optional custom fallback fonts (used only if <= 12px for 320x180 mode)
        self._custom_fb_body: Optional[pygame.font.Font] = (
            font if (font and font.get_height() <= 12) else None
        )
        self._last_scale: float = 1.0
        self._high_res_active: bool = False

    # ======================================================================
    # Font Cache & Coordinate Scale Helpers
    # ======================================================================

    @property
    def click_scale(self) -> float:
        """Multiplier converting virtual X offsets into active wrapping font pixels."""
        return self._last_scale if self._high_res_active else 1.0

    def ensure_high_res_fonts(self, scale: float) -> bool:
        """Ensures shared FontCache high-res fonts match ``scale``; returns True if dirty."""
        was_high_res = self._high_res_active
        self._high_res_active = True
        self._last_scale = scale
        dirty = self._font_cache.ensure_scale(scale)
        return dirty or (not was_high_res)

    def get_active_font_and_width(
        self, max_editor_width: int
    ) -> Tuple[pygame.font.Font, int]:
        """Returns ``(active_font, max_pixel_width)`` in matching wrapping pixel space."""
        if self._high_res_active:
            ctx = FrameContext.for_screen(
                pygame.Surface((1, 1)), scale=self._last_scale
            )
            return (
                self._font_cache.get("serif", ctx),
                max(20, int(max_editor_width * self._last_scale)),
            )

        fb_font = self._custom_fb_body or self._font_cache.get(
            "serif", FrameContext.for_fallback(pygame.Surface((1, 1)))
        )
        return fb_font, max_editor_width

    # ======================================================================
    # Single-Pass & Legacy Rendering Entry Points
    # ======================================================================

    def draw(self, view: EditorView, frame: FrameContext) -> None:
        """Renders the right control column and left ruled notebook in one pass."""
        if frame.high_res:
            if self.ensure_high_res_fonts(frame.scale):
                view.buffer.mark_dirty()
        elif self._high_res_active:
            self._high_res_active = False
            self._last_scale = 1.0
            view.buffer.mark_dirty()

        active_font, active_max_w = self.get_active_font_and_width(
            view.max_editor_width
        )
        render_editor_sidebar(frame, view)
        render_editor_paper(frame, view, active_font, active_max_w)

    def render_high_res(
        self,
        view: EditorView,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
    ) -> None:
        """Legacy Pass 2 high-res projection shim."""
        self.draw(
            view,
            FrameContext.for_screen(
                surface,
                virtual_mouse_pos=virtual_mouse_pos,
                scale=scale,
                offset=offset,
            ),
        )

    def render_fallback(
        self,
        view: EditorView,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        """Legacy Pass 1 320x180 fallback shim."""
        self.draw(view, FrameContext.for_fallback(surface, virtual_mouse_pos))