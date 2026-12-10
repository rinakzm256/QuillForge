"""Single-line sanitized text input field with blinking caret and trailing clipping."""

from __future__ import annotations

from typing import Callable, Optional

import pygame

from ui_core.frame_context import (
    ColorRGB,
    FrameContext,
    fit_trailing_text,
    get_font_cache,
)

__all__ = ["TextInputField"]


class TextInputField:
    """Single-line text input widget in 320x180 virtual space."""

    def __init__(
        self,
        rect: pygame.Rect,
        initial_value: str = "",
        max_length: int = 30,
        char_filter: Optional[Callable[[str], bool]] = None,
        on_change: Optional[Callable[[str], None]] = None,
        on_submit: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.rect = rect
        self.value = initial_value
        self.max_length = max_length
        self.char_filter = char_filter or (lambda ch: ch.isalnum() or ch in ("_", "-", " "))
        self.on_change = on_change
        self.on_submit = on_submit

    @property
    def is_valid(self) -> bool:
        """Returns True when ``value`` contains at least one non-whitespace character."""
        return bool(self.value.strip())

    def handle_event(self, event: pygame.event.Event) -> bool:
        """Processes KEYDOWN (backspace/enter) and TEXTINPUT events."""
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.on_submit is not None:
                    self.on_submit(self.value)
                return True

            if event.key == pygame.K_BACKSPACE:
                if self.value:
                    self.value = self.value[:-1]
                    if self.on_change is not None:
                        self.on_change(self.value)
                return True

        elif event.type == pygame.TEXTINPUT:
            sanitized = "".join(ch for ch in event.text if self.char_filter(ch))
            remaining = self.max_length - len(self.value)
            if remaining > 0 and sanitized:
                self.value += sanitized[:remaining]
            if self.on_change is not None:
                self.on_change(self.value)
            return True

        return False

    def draw(
        self,
        frame: FrameContext,
        *,
        bg_color: ColorRGB = (15, 20, 28),
        valid_border: ColorRGB = (0, 200, 150),
        invalid_border: ColorRGB = (210, 70, 70),
        text_color: ColorRGB = (245, 245, 245),
        blink_cursor: bool = True,
    ) -> pygame.Rect:
        """Projects ``self.rect`` and draws the input frame, text, and blinking caret."""
        target = frame.target
        fonts = get_font_cache()

        input_s = frame.project_rect(self.rect)
        border_color = valid_border if self.is_valid else invalid_border

        pygame.draw.rect(target, bg_color, input_s, border_radius=frame.inner_radius)
        pygame.draw.rect(
            target,
            border_color,
            input_s,
            width=frame.border_w,
            border_radius=frame.inner_radius,
        )

        display_str = self.value
        if blink_cursor and (pygame.time.get_ticks() // 400) % 2 == 0:
            display_str += "_"

        font = fonts.get("body", frame)
        inner_pad = frame.sw(4)
        visible_txt = fit_trailing_text(
            display_str, font, max(12, input_s.width - (inner_pad * 2))
        )
        txt_surf = font.render(visible_txt, frame.antialias, text_color)
        ty = input_s.y + (input_s.height - txt_surf.get_height()) // 2 + frame.pixel_y_nudge
        target.blit(txt_surf, (input_s.x + inner_pad, ty))
        return input_s