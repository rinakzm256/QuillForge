"""Abstract base class and visual themes for input-blocking modal dialogs."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

import pygame

from ui_core.frame_context import (
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
    ColorRGB,
    ColorRGBA,
    FrameContext,
    fit_text,
    get_font_cache,
)
from ui_core.widgets import PillButton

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
    """Color palette defining a modal card's backdrop, borders, and typography."""

    dim_color: ColorRGBA = (0, 0, 0, 165)
    bg_color: ColorRGB = (25, 32, 42)
    outer_border: ColorRGB = (120, 144, 156)
    inner_border: ColorRGB = (45, 55, 70)
    title_color: ColorRGB = (230, 235, 240)
    subtitle_color: ColorRGB = (175, 195, 205)
    divider_color: Optional[ColorRGB] = (55, 68, 84)


MODAL_THEME_SLATE = ModalTheme()

MODAL_THEME_TEAL = ModalTheme(
    outer_border=(0, 180, 140),
    inner_border=(40, 52, 65),
    title_color=(0, 220, 170),
    divider_color=None,
)

MODAL_THEME_DANGER = ModalTheme(
    bg_color=(36, 28, 28),
    outer_border=(210, 85, 85),
    inner_border=(55, 38, 38),
    title_color=(255, 110, 110),
    divider_color=(95, 52, 52),
)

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
    """Base class for input-blocking modal dialogs layered over an active view."""

    def __init__(
        self,
        event_bus: Any,
        box_rect: pygame.Rect,
        title: str,
        dismiss_event: Optional[Any] = None,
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

    def emit(self, event: Any, **kwargs: Any) -> None:
        """Dispatches a typed event object (or legacy payload) via EventBus."""
        if self.event_bus is not None and hasattr(self.event_bus, "emit"):
            if kwargs:
                self.event_bus.emit(event, **kwargs)
            else:
                self.event_bus.emit(event)

    def dismiss(self) -> None:
        """Emits ``self.dismiss_event`` so the host overlay manager closes this modal."""
        if self.dismiss_event is not None:
            self.emit(self.dismiss_event)

    def process_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> bool:
        """Routes button clicks, subclass events, and ESC while blocking lower layers."""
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
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int],
    ) -> bool:
        """Optional hook for subclass-specific keyboard, scroll, or list interactions."""
        return False

    @abstractmethod
    def _draw_content(self, frame: FrameContext, box_s: pygame.Rect) -> None:
        """Renders modal-specific content inside the projected card bounds ``box_s``."""

    def draw(self, frame: FrameContext) -> None:
        """Draws the dimmed backdrop, double-bordered card, header, body, and buttons."""
        target = frame.target
        fonts = get_font_cache()

        # 1. Dimmed backdrop over the projected 320x180 viewport
        if not frame.high_res:
            dim_mask = pygame.Surface((VIRTUAL_WIDTH, VIRTUAL_HEIGHT), pygame.SRCALPHA)
            dim_mask.fill(self.theme.dim_color)
            target.blit(dim_mask, (0, 0))
        else:
            dim_mask = pygame.Surface(
                (frame.sw(VIRTUAL_WIDTH), frame.sh(VIRTUAL_HEIGHT)), pygame.SRCALPHA
            )
            dim_mask.fill(self.theme.dim_color)
            target.blit(dim_mask, frame.offset)

        # 2. Double-bordered modal card
        box_s = frame.project_rect(self.box_rect)
        inset = max(4, int(2.0 * frame.scale)) if frame.high_res else 2

        pygame.draw.rect(
            target, self.theme.bg_color, box_s, border_radius=frame.outer_radius
        )
        pygame.draw.rect(
            target,
            self.theme.outer_border,
            box_s,
            width=frame.border_w,
            border_radius=frame.outer_radius,
        )
        pygame.draw.rect(
            target,
            self.theme.inner_border,
            box_s.inflate(-inset * 2, -inset * 2),
            width=frame.border_w,
            border_radius=frame.inner_radius,
        )

        # 3. Header title, optional subtitle, and optional divider rule
        pad_x = frame.sw(8)
        left_x = box_s.x + pad_x
        right_x = box_s.right - pad_x
        max_inner_w = box_s.width - (pad_x * 2)

        title_font = fonts.get("heading", frame)
        title_surf = title_font.render(self.title, frame.antialias, self.theme.title_color)
        target.blit(title_surf, (left_x, box_s.y + frame.sh(6.5)))

        if self.subtitle:
            sub_font = fonts.get("small", frame)
            trunc_sub = fit_text(self.subtitle, sub_font, max_inner_w, ellipsis=True)
            sub_surf = sub_font.render(
                trunc_sub, frame.antialias, self.theme.subtitle_color
            )
            target.blit(sub_surf, (left_x, box_s.y + frame.sh(self.subtitle_offset_y)))

        if self.theme.divider_color is not None:
            div_y = box_s.y + frame.sh(self.divider_offset_y)
            pygame.draw.line(
                target,
                self.theme.divider_color,
                (left_x, div_y),
                (right_x, div_y),
                width=frame.divider_w,
            )

        # 4. Modal body content
        self._draw_content(frame, box_s)

        # 5. Interactive action buttons
        for button in self.buttons:
            button.draw(frame)