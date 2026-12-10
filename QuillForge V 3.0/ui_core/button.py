"""Rounded pill button widget and reusable button style presets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Tuple

import pygame

from ui_core.frame_context import (
    ColorRGB,
    FrameContext,
    fit_text,
    get_font_cache,
)

__all__ = [
    "ButtonStyle",
    "BTN_PRIMARY",
    "BTN_DANGER",
    "BTN_NEUTRAL",
    "BTN_DISABLED",
    "BTN_CLOSE",
    "PillButton",
]


@dataclass(frozen=True)
class ButtonStyle:
    """Color and typography palette for a PillButton."""

    bg_normal: ColorRGB
    bg_hover: ColorRGB
    border_color: ColorRGB
    text_color: ColorRGB = (255, 255, 255)
    font_role: str = "tab"


BTN_PRIMARY = ButtonStyle(
    bg_normal=(46, 125, 50),
    bg_hover=(56, 142, 60),
    border_color=(20, 60, 25),
)

BTN_DANGER = ButtonStyle(
    bg_normal=(145, 42, 42),
    bg_hover=(190, 55, 55),
    border_color=(255, 120, 120),
)

BTN_NEUTRAL = ButtonStyle(
    bg_normal=(52, 64, 74),
    bg_hover=(75, 88, 98),
    border_color=(145, 168, 188),
)

BTN_DISABLED = ButtonStyle(
    bg_normal=(65, 75, 70),
    bg_hover=(65, 75, 70),
    border_color=(20, 60, 25),
    text_color=(130, 140, 135),
)

BTN_CLOSE = ButtonStyle(
    bg_normal=(175, 50, 50),
    bg_hover=(220, 70, 70),
    border_color=(255, 120, 120),
)


class PillButton:
    """Interactive rounded pill button, chip, or badge in 320x180 virtual space."""

    def __init__(
        self,
        rect: pygame.Rect,
        label: str,
        on_click: Optional[Callable[[], None]] = None,
        style: ButtonStyle = BTN_PRIMARY,
        disabled_style: Optional[ButtonStyle] = BTN_DISABLED,
        enabled: bool = True,
        force_hover: Optional[bool] = None,
    ) -> None:
        self.rect = rect
        self.label = label
        self.on_click = on_click
        self.style = style
        self.disabled_style = disabled_style
        self.enabled = enabled
        self.force_hover = force_hover

    def handle_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int],
    ) -> bool:
        """Handles left-click hit-testing and fires ``on_click`` when hit."""
        if not self.enabled or self.on_click is None:
            return False

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(virtual_mouse_pos):
                self.on_click()
                return True

        return False

    def draw(self, frame: FrameContext) -> pygame.Rect:
        """Projects ``self.rect`` and draws the pill button with a centered label."""
        target = frame.target
        fonts = get_font_cache()

        active_style = (
            self.disabled_style
            if (not self.enabled and self.disabled_style is not None)
            else self.style
        )
        rect_s = frame.project_rect(self.rect)
        is_hover = (
            self.force_hover
            if self.force_hover is not None
            else (self.enabled and self.rect.collidepoint(frame.mouse_pos))
        )
        bg_color = active_style.bg_hover if is_hover else active_style.bg_normal

        pygame.draw.rect(target, bg_color, rect_s, border_radius=frame.inner_radius)
        pygame.draw.rect(
            target,
            active_style.border_color,
            rect_s,
            width=frame.border_w,
            border_radius=frame.inner_radius,
        )

        font = fonts.get(active_style.font_role, frame)
        fitted = fit_text(
            self.label, font, max(8, rect_s.width - frame.sw(3)), ellipsis=False
        )
        txt_surf = font.render(fitted, frame.antialias, active_style.text_color)
        tx = rect_s.x + (rect_s.width - txt_surf.get_width()) // 2
        ty = rect_s.y + (rect_s.height - txt_surf.get_height()) // 2 + frame.pixel_y_nudge
        target.blit(txt_surf, (tx, ty))
        return rect_s