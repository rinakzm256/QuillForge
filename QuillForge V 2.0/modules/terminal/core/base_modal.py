"""Abstract base class and visual themes for all CRT terminal modal overlays.

`BaseModal` standardizes:
    * Input blocking (`process_event` always returns `True` while active).
    * `Escape` key dismissal and `EventBus.emit()` helper compliance.
    * Automatic click routing and rendering for `self.buttons` (`List[PillButton]`).
    * Dual-pass CRT dimmer backdrop, double-bordered frame, title, subtitle, and divider.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

import pygame

from .render_context import (
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
    ColorRGB,
    ColorRGBA,
    RenderContext,
    fit_text,
    get_font_cache,
)
from .widgets import PillButton

__all__ = [
    "ModalTheme",
    "MODAL_THEME_SLATE",
    "MODAL_THEME_TEAL",
    "MODAL_THEME_DANGER",
    "MODAL_THEME_PARCHMENT",
    "BaseModal",
]


@dataclass(frozen=True)
class ModalTheme:
    """Color palette defining a `BaseModal` card's backdrop, borders, and typography."""

    dim_color: ColorRGBA = (0, 0, 0, 165)
    bg_color: ColorRGB = (25, 32, 42)
    outer_border: ColorRGB = (120, 144, 156)
    inner_border: ColorRGB = (45, 55, 70)
    title_color: ColorRGB = (230, 235, 240)
    subtitle_color: ColorRGB = (175, 195, 205)
    divider_color: Optional[ColorRGB] = (55, 68, 84)


#: Dark slate-blue dialog theme (`FileBrowserModal`).
MODAL_THEME_SLATE = ModalTheme()

#: Dark slate with emerald/teal accents (`SaveAsModal`).
MODAL_THEME_TEAL = ModalTheme(
    outer_border=(0, 180, 140),
    inner_border=(40, 52, 65),
    title_color=(0, 220, 170),
    divider_color=None,
)

#: Dark crimson warning dialog theme (`ConfirmAbandonModal`).
MODAL_THEME_DANGER = ModalTheme(
    bg_color=(36, 28, 28),
    outer_border=(210, 85, 85),
    inner_border=(55, 38, 38),
    title_color=(255, 110, 110),
    divider_color=(95, 52, 52),
)

#: Warm parchment evaluation card theme (`EvaluationModal`).
MODAL_THEME_PARCHMENT = ModalTheme(
    dim_color=(15, 20, 25, 165),
    bg_color=(245, 240, 225),
    outer_border=(128, 0, 32),
    inner_border=(180, 50, 60),
    title_color=(128, 0, 32),
    subtitle_color=(80, 90, 95),
    divider_color=(200, 190, 175),
)


class BaseModal(ABC):
    """Abstract base class for input-blocking CRT terminal overlay dialogs.

    Subclasses configure `box_rect`, `title`, `dismiss_event`, and `theme` in
    `__init__`, populate `self.buttons` with `PillButton` instances, and implement
    `_draw_content(surface, ctx, box_s)` for domain-specific body elements.

    Attributes:
        event_bus: Central pub/sub event bus supporting `.emit(event_name, **kwargs)`.
        box_rect: Modal card bounds in 320x180 virtual coordinates.
        title: Header string rendered at the top-left of the modal card.
        dismiss_event: Event name emitted when `dismiss()` is invoked.
        theme: `ModalTheme` color palette.
        divider_offset_y: Vertical virtual offset from `box_rect.y` to header rule.
        subtitle: Optional secondary line rendered below `title`.
        subtitle_offset_y: Vertical virtual offset from `box_rect.y` to `subtitle`.
        close_on_escape: Whether pressing `ESC` automatically calls `dismiss()`.
        buttons: Interactive `PillButton` list automatically routed and rendered.
    """

    def __init__(
        self,
        event_bus: Any,
        box_rect: pygame.Rect,
        title: str,
        dismiss_event: str,
        *,
        theme: ModalTheme = MODAL_THEME_SLATE,
        divider_offset_y: float = 19.0,
        subtitle: Optional[str] = None,
        subtitle_offset_y: float = 16.5,
        close_on_escape: bool = True,
    ) -> None:
        self.event_bus = event_bus
        self.box_rect = box_rect
        self.title = title
        self.dismiss_event = dismiss_event
        self.theme = theme
        self.divider_offset_y = divider_offset_y
        self.subtitle = subtitle
        self.subtitle_offset_y = subtitle_offset_y
        self.close_on_escape = close_on_escape
        self.buttons: List[PillButton] = []

    def emit(self, event_name: str, **kwargs: Any) -> None:
        """Safely emits a keyword-argument payload onto `self.event_bus`."""
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(event_name, **kwargs)

    def dismiss(self) -> None:
        """Emits `self.dismiss_event` so `TerminalOS` closes this modal layer."""
        if self.dismiss_event:
            self.emit(self.dismiss_event)

    def process_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int] = (0, 0)
    ) -> bool:
        """Routes button clicks, subclass events, and `ESC` while blocking lower layers.

        Args:
            event: Incoming Pygame event.
            virtual_mouse_pos: Cursor `(mx, my)` in 320x180 virtual coordinates.

        Returns:
            Always `True` so underlying terminal tabs do not receive leaked input.
        """
        for button in self.buttons:
            if button.handle_event(event, virtual_mouse_pos):
                return True

        if self._on_event(event, virtual_mouse_pos):
            return True

        if (
            self.close_on_escape
            and event.type == pygame.KEYDOWN
            and event.key == pygame.K_ESCAPE
        ):
            self.dismiss()
            return True

        return True

    def _on_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        """Optional hook for subclass-specific keyboard, scroll, or list events.

        Args:
            event: Incoming Pygame event.
            virtual_mouse_pos: Cursor `(mx, my)` in 320x180 virtual coordinates.

        Returns:
            `True` if the subclass handled the event, `False` otherwise.
        """
        return False

    @abstractmethod
    def _draw_content(
        self, surface: pygame.Surface, ctx: RenderContext, box_s: pygame.Rect
    ) -> None:
        """Renders subclass-specific content inside the projected modal card `box_s`.

        Args:
            surface: Target `pygame.Surface` to draw onto.
            ctx: Active `RenderContext`.
            box_s: Projected screen-space `pygame.Rect` of `self.box_rect`.
        """

    def _draw(self, surface: pygame.Surface, ctx: RenderContext) -> None:
        """Executes the shared modal rendering pipeline for Pass 1 or Pass 2."""
        fonts = get_font_cache()

        # 1. Dimmed Mask over projected 320x180 CRT viewport
        if not ctx.high_res:
            surface.fill(self.theme.dim_color)
        else:
            dim_mask = pygame.Surface(
                (ctx.sw(VIRTUAL_WIDTH), ctx.sh(VIRTUAL_HEIGHT)), pygame.SRCALPHA
            )
            dim_mask.fill(self.theme.dim_color)
            surface.blit(dim_mask, ctx.offset)

        # 2. Double-Bordered Card Frame
        box_s = ctx.project_rect(self.box_rect)
        inset = max(4, int(2.0 * ctx.scale)) if ctx.high_res else 2

        pygame.draw.rect(
            surface, self.theme.bg_color, box_s, border_radius=ctx.outer_radius
        )
        pygame.draw.rect(
            surface,
            self.theme.outer_border,
            box_s,
            width=ctx.border_w,
            border_radius=ctx.outer_radius,
        )
        pygame.draw.rect(
            surface,
            self.theme.inner_border,
            box_s.inflate(-inset * 2, -inset * 2),
            width=ctx.border_w,
            border_radius=ctx.inner_radius,
        )

        # 3. Header Title, Optional Subtitle, and Optional Divider
        pad_x = ctx.sw(8)
        left_x = box_s.x + pad_x
        right_x = box_s.right - pad_x
        max_inner_w = box_s.width - (pad_x * 2)

        title_font = fonts.get("heading", ctx)
        title_surf = title_font.render(self.title, ctx.antialias, self.theme.title_color)
        surface.blit(title_surf, (left_x, box_s.y + ctx.sh(6.5)))

        if self.subtitle:
            sub_font = fonts.get("small", ctx)
            trunc_sub = fit_text(self.subtitle, sub_font, max_inner_w, ellipsis=True)
            sub_surf = sub_font.render(
                trunc_sub, ctx.antialias, self.theme.subtitle_color
            )
            surface.blit(sub_surf, (left_x, box_s.y + ctx.sh(self.subtitle_offset_y)))

        if self.theme.divider_color is not None:
            div_y = box_s.y + ctx.sh(self.divider_offset_y)
            pygame.draw.line(
                surface,
                self.theme.divider_color,
                (left_x, div_y),
                (right_x, div_y),
                width=ctx.divider_w,
            )

        # 4. Subclass Body Content
        self._draw_content(surface, ctx, box_s)

        # 5. Interactive Action Buttons
        for button in self.buttons:
            button.render(surface, ctx)

    def render_high_res(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Optional[Tuple[int, int]] = None,
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
    ) -> None:
        """Pass 2: Draws crisp 1:1 native-resolution modal overlay onto `surface`."""
        self._draw(
            surface,
            RenderContext.for_high_res(virtual_mouse_pos or (0, 0), scale, offset),
        )

    def render(self, virtual_mouse_pos: Optional[Tuple[int, int]] = None) -> pygame.Surface:
        """Pass 1: Returns a standalone 320x180 fallback modal surface."""
        surface = pygame.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT), pygame.SRCALPHA)
        self._draw(surface, RenderContext.for_fallback(virtual_mouse_pos or (0, 0)))
        return surface