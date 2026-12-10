"""Confirmation modal warning before permanently deleting an in-progress manuscript.

Single Responsibility:
    Displays a danger-themed confirmation dialog over `FileBrowserModal` when the
    player clicks **DELETE** on an in-progress draft, preventing accidental loss of
    manuscript text and contract sidecar data.

EventBus Emissions:
    * ``CONFIRM_DELETE_DRAFT``: Emitted with ``filename=self.filename`` when the
      player confirms deletion.
    * ``CONFIRM_DELETE_DISMISSED``: Emitted on either confirmation or cancellation
      so ``TerminalOS`` closes the overlay.
"""

from __future__ import annotations

from typing import Any

import pygame

from ..core import (
    BTN_DANGER,
    BTN_NEUTRAL,
    MODAL_THEME_DANGER,
    BaseModal,
    PillButton,
    RenderContext,
    fit_text,
    get_font_cache,
)

__all__ = ["ConfirmDeleteModal"]


class ConfirmDeleteModal(BaseModal):
    """Modal overlay confirming permanent deletion of an in-progress manuscript draft.

    Attributes:
        filename (str): Target ``.txt`` filename slated for deletion.
    """

    def __init__(self, event_bus: Any, filename: str) -> None:
        """Initializes the delete confirmation modal centered within the 320x180 CRT glass.

        Args:
            event_bus: Central pub/sub `EventBus` instance.
            filename: Target draft filename (e.g., `"my_story.txt"`).
        """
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
        """Emits `CONFIRM_DELETE_DRAFT` for `self.filename` and dismisses the modal."""
        self.emit("CONFIRM_DELETE_DRAFT", filename=self.filename)
        self.dismiss()

    def _draw_content(
        self, surface: pygame.Surface, ctx: RenderContext, box_s: pygame.Rect
    ) -> None:
        """Renders the warning message and target filename inside the danger modal frame."""
        fonts = get_font_cache()
        body_font = fonts.get("body", ctx)
        bold_font = fonts.get("bold", ctx)

        pad_x = box_s.x + ctx.sw(8)
        max_w = max(20, box_s.width - ctx.sw(16))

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

        surface.blit(
            body_font.render(line_1, ctx.antialias, (225, 215, 215)),
            (pad_x, box_s.y + ctx.sh(24)),
        )
        surface.blit(
            bold_font.render(target_str, ctx.antialias, (255, 165, 165)),
            (pad_x, box_s.y + ctx.sh(37)),
        )
        surface.blit(
            body_font.render(line_3, ctx.antialias, (195, 180, 180)),
            (pad_x, box_s.y + ctx.sh(51)),
        )