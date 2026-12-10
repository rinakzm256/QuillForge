"""Drop-shadowed parchment tooltip card clamped inside configurable virtual bounds."""

from __future__ import annotations

from typing import Optional, Tuple

import pygame

from ui_core.frame_context import (
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
    ColorRGB,
    FrameContext,
    fit_text,
    get_font_cache,
    wrap_text,
)

__all__ = ["TooltipCard", "CrtTooltip"]


class TooltipCard:
    """Renders a drop-shadowed detail tooltip clamped inside ``bounds_rect``."""

    @staticmethod
    def draw(
        frame: FrameContext,
        anchor_virtual: Tuple[int, int],
        title: str,
        subtitle: str,
        primary_text: str,
        secondary_text: str,
        *,
        bounds_rect: Optional[pygame.Rect] = None,
        box_w: int = 152,
        border_color: ColorRGB = (46, 125, 50),
        title_color: ColorRGB = (20, 60, 25),
        secondary_color: ColorRGB = (130, 55, 25),
    ) -> None:
        """Draws a parchment detail card near ``anchor_virtual`` clamped to ``bounds_rect``."""
        target = frame.target
        fonts = get_font_cache()
        bounds = bounds_rect or pygame.Rect(0, 0, VIRTUAL_WIDTH, VIRTUAL_HEIGHT)

        title_font = fonts.get("bold", frame)
        sub_font = fonts.get("small", frame)
        body_font = fonts.get("body", frame)

        pad_s = frame.sw(5)
        inner_w_s = max(20, frame.sw(box_w) - (pad_s * 2))

        primary_lines = wrap_text(primary_text, body_font, inner_w_s)
        secondary_lines = wrap_text(secondary_text, sub_font, inner_w_s)

        line_h_body_v = body_font.get_linesize() / max(0.1, frame.scale)
        line_h_sub_v = sub_font.get_linesize() / max(0.1, frame.scale)
        box_h = int(
            24
            + (len(primary_lines) * line_h_body_v)
            + (len(secondary_lines) * line_h_sub_v)
        )

        vx = anchor_virtual[0] + 6
        vy = anchor_virtual[1] + 6
        if vx + box_w > bounds.right - 2:
            vx = anchor_virtual[0] - box_w - 6
        if vy + box_h > bounds.bottom - 2:
            vy = anchor_virtual[1] - box_h - 6
        vx = max(bounds.left + 2, min(vx, bounds.right - box_w - 2))
        vy = max(bounds.top + 2, min(vy, bounds.bottom - box_h - 2))

        card_s = frame.project_rect(pygame.Rect(vx, vy, box_w, box_h))
        shadow_offset = max(2, int(1.2 * frame.scale)) if frame.high_res else 2

        pygame.draw.rect(
            target,
            (15, 20, 25),
            card_s.move(shadow_offset, shadow_offset),
            border_radius=frame.inner_radius,
        )
        pygame.draw.rect(target, (252, 248, 238), card_s, border_radius=frame.inner_radius)
        pygame.draw.rect(
            target,
            border_color,
            card_s,
            width=frame.border_w,
            border_radius=frame.inner_radius,
        )

        cy = card_s.y + frame.sh(3.5)
        title_surf = title_font.render(
            fit_text(title, title_font, inner_w_s), frame.antialias, title_color
        )
        target.blit(title_surf, (card_s.x + pad_s, cy))
        cy += title_font.get_linesize()

        sub_surf = sub_font.render(
            fit_text(subtitle, sub_font, inner_w_s), frame.antialias, (85, 95, 100)
        )
        target.blit(sub_surf, (card_s.x + pad_s, cy))
        cy += sub_font.get_linesize() + frame.sh(1.5)

        pygame.draw.line(
            target,
            (205, 198, 185),
            (card_s.x + pad_s, cy),
            (card_s.right - pad_s, cy),
            width=frame.divider_w,
        )
        cy += frame.sh(2.5)

        for line in primary_lines:
            target.blit(
                body_font.render(line, frame.antialias, (35, 40, 45)),
                (card_s.x + pad_s, cy),
            )
            cy += body_font.get_linesize()

        cy += frame.sh(1.5)
        for line in secondary_lines:
            target.blit(
                sub_font.render(line, frame.antialias, secondary_color),
                (card_s.x + pad_s, cy),
            )
            cy += sub_font.get_linesize()


#: Alias preserved for callers importing ``CrtTooltip``.
CrtTooltip = TooltipCard