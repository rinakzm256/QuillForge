"""Confirmation modal warning before permanently deleting an in-progress manuscript."""

from __future__ import annotations

from typing import Any

import pygame

from ui_core.base_modal import MODAL_THEME_DANGER, BaseModal
from ui_core.button import BTN_DANGER, BTN_NEUTRAL, PillButton
from ui_core.font_cache import fit_text, get_font_cache
from ui_core.frame_context import FrameContext

__all__ = ["ConfirmDeleteModal"]


class ConfirmDeleteModal(BaseModal):
    """Modal overlay confirming permanent deletion of an in-progress manuscript draft."""

    def __init__(self, event_bus: Any, filename: str) -> None:
        self.filename: str = filename

        box_rect = pygame.Rect(48, 44, 224, 90)
        super().__init__(
            event_bus=event_bus,
            box_rect=box_rect,
            title="DELETE IN-PROGRESS DRAFT?",
            dismiss_event="CONFIRM_DELETE_DISMISSED",
            theme=MODAL_THEME_DANGER,
            divider_offset_y=18.0,
        )

        self.delete_btn = pygame.Rect(
            self.box_rect.right - 104,
            self.box_rect.bottom - 21,
            46,
            14,
        )
        self.cancel_btn = pygame.Rect(
            self.box_rect.right - 54,
            self.box_rect.bottom - 21,
            46,
            14,
        )

        self.buttons = [
            PillButton(
                rect=self.delete_btn,
                label="DELETE",
                on_click=self._confirm_delete,
                style=BTN_DANGER,
            ),
            PillButton(
                rect=self.cancel_btn,
                label="CANCEL",
                on_click=self.dismiss,
                style=BTN_NEUTRAL,
            ),
        ]

    def _confirm_delete(self) -> None:
        """Emits ``CONFIRM_DELETE_DRAFT`` for ``self.filename`` and dismisses the modal."""
        self.emit("CONFIRM_DELETE_DRAFT", filename=self.filename)
        self.dismiss()

    def _draw_content(self, frame: FrameContext, box_s: pygame.Rect) -> None:
        """Renders the warning message and target filename inside the danger modal frame."""
        target = frame.target
        fonts = get_font_cache()
        body_font = fonts.get("body", frame)
        bold_font = fonts.get("bold", frame)

        pad_x = box_s.x + frame.sw(8)
        max_w = max(20, box_s.width - frame.sw(16))

        line_1 = fit_text(
            "Permanently delete this draft and its contract data?",
            body_font,
            max_w,
            ellipsis=True,
        )
        target_str = fit_text(
            f'"{self.filename}"',
            bold_font,
            max_w,
            ellipsis=True,
        )
        line_3 = fit_text(
            "This action cannot be undone.",
            body_font,
            max_w,
            ellipsis=True,
        )

        target.blit(
            body_font.render(line_1, frame.antialias, (225, 215, 215)),
            (pad_x, box_s.y + frame.sh(24)),
        )
        target.blit(
            bold_font.render(target_str, frame.antialias, (255, 165, 165)),
            (pad_x, box_s.y + frame.sh(37)),
        )
        target.blit(
            body_font.render(line_3, frame.antialias, (195, 180, 180)),
            (pad_x, box_s.y + frame.sh(51)),
        )