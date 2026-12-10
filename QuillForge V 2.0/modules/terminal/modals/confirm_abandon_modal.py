"""Modal overlay confirming displacement of the oldest active contract at 3/3 capacity."""

from __future__ import annotations

from typing import Any, Dict, Tuple

import pygame

from ..core import (
    BTN_DANGER,
    BTN_NEUTRAL,
    MODAL_THEME_DANGER,
    BaseModal,
    PillButton,
    RenderContext,
    get_font_cache,
    wrap_text,
)

__all__ = ["ConfirmAbandonModal"]


class ConfirmAbandonModal(BaseModal):
    """Modal overlay warning the player when accepting a new contract will displace
    their oldest active contract (3/3 capacity) on the CRT terminal.
    """

    def __init__(
        self,
        event_bus: Any,
        oldest_contract: Dict[str, Any],
        new_contract: Dict[str, Any],
    ) -> None:
        self.oldest_contract = oldest_contract
        self.new_contract = new_contract

        # Centered within 320x180 CRT glass (x: 28..292, y: 24..156)
        box_rect = pygame.Rect(40, 36, 240, 108)
        self.confirm_btn = pygame.Rect(114, 120, 78, 16)
        self.cancel_btn = pygame.Rect(196, 120, 74, 16)

        super().__init__(
            event_bus=event_bus,
            box_rect=box_rect,
            title="MAXIMUM ACTIVE CONTRACTS REACHED (3/3)",
            dismiss_event="CONFIRM_ABANDON_DISMISSED",
            theme=MODAL_THEME_DANGER,
            divider_offset_y=17.0,
            close_on_escape=True,
        )

        self.buttons = [
            PillButton(
                rect=self.confirm_btn,
                label="REPLACE OLDEST",
                on_click=self._confirm_replace,
                style=BTN_DANGER,
            ),
            PillButton(
                rect=self.cancel_btn,
                label="KEEP ACTIVE",
                on_click=self.dismiss,
                style=BTN_NEUTRAL,
            ),
        ]

    def _on_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        """Allows Enter to confirm replacing the oldest active contract."""
        if event.type == pygame.KEYDOWN and event.key in (
            pygame.K_RETURN,
            pygame.K_KP_ENTER,
        ):
            self._confirm_replace()
            return True
        return False

    def _confirm_replace(self) -> None:
        """Accepts the incoming contract with `abandon_oldest=True` and closes modal."""
        self.emit(
            "CONTRACT_ACCEPTED",
            contract=self.new_contract,
            abandon_oldest=True,
        )
        self.dismiss()

    def _draw_content(
        self, surface: pygame.Surface, ctx: RenderContext, box_s: pygame.Rect
    ) -> None:
        """Renders wrapped warning copy and the highlighted contract being replaced."""
        fonts = get_font_cache()
        body_font = fonts.get("body", ctx)
        bold_font = fonts.get("bold", ctx)

        oldest_pub = self.oldest_contract.get("publisher", "Oldest Publisher")
        oldest_genre = (
            str(self.oldest_contract.get("genre", "Article")).split("/")[0].strip()
        )
        new_pub = self.new_contract.get("publisher", "New Publisher")

        pad_x = ctx.sw(8)
        max_text_w = box_s.width - (pad_x * 2)
        body_msg = (
            f"You already have 3 active contracts. Accepting {new_pub}'s job "
            "will automatically ABANDON your oldest contract:"
        )
        target_msg = f"'{oldest_pub} ({oldest_genre})'"

        line_h = body_font.get_linesize()
        cy = box_s.y + ctx.sh(22.0)
        for line in wrap_text(body_msg, body_font, max_text_w):
            line_surf = body_font.render(line, ctx.antialias, (225, 215, 215))
            surface.blit(line_surf, (box_s.x + pad_x, cy))
            cy += line_h

        cy += max(4, int(2.5 * ctx.scale)) if ctx.high_res else 2
        for line in wrap_text(target_msg, bold_font, max_text_w):
            target_surf = bold_font.render(line, ctx.antialias, (255, 150, 150))
            surface.blit(target_surf, (box_s.x + pad_x, cy))
            cy += line_h