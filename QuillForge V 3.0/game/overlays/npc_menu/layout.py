"""Responsive 16:9 geometry, trapezoid slope boundaries, and slide offsets for NPC menus."""

from __future__ import annotations

from typing import Any, Dict, List

import pygame

__all__ = ["NPCMenuLayoutEngine"]


class NPCMenuLayoutEngine:
    """Computes responsive 16:9 geometry, trapezoid slope boundaries, and slide offsets."""

    PANEL_TOP_REL_Y: float = 0.033
    PANEL_BOT_REL_Y: float = 0.972
    PANEL_TOP_REL_X: float = 0.634
    PANEL_BOT_REL_X: float = 0.488

    def get_trapezoid_inner_right(self, bg_rect: pygame.Rect, rest_y: float) -> int:
        """Computes the inner-right X coordinate of the trapezoidal backdrop at ``rest_y``.

        Maintains a uniform inner margin inside the slanted right border of the speech panel.
        """
        if bg_rect.height <= 0:
            return bg_rect.right - 20

        rel_y = (rest_y - bg_rect.y) / bg_rect.height
        span_y = max(0.001, self.PANEL_BOT_REL_Y - self.PANEL_TOP_REL_Y)
        t = min(1.0, max(0.0, (rel_y - self.PANEL_TOP_REL_Y) / span_y))
        rel_x = self.PANEL_TOP_REL_X + (self.PANEL_BOT_REL_X - self.PANEL_TOP_REL_X) * t

        margin = max(12, int(round(bg_rect.width * 0.015)))
        return int(round(bg_rect.x + bg_rect.width * rel_x)) - margin

    def compute_layout(
        self,
        surface: pygame.Surface,
        bg_aspect: float,
        entrance_progress: float,
    ) -> Dict[str, Any]:
        """Computes responsive screen rectangles with synchronized bottom-up slide offset."""
        sw, sh = surface.get_size()

        pad = 40 if sw >= 640 else 8
        max_w = max(240, sw - pad)
        max_h = max(140, sh - pad)

        if max_w / max_h > bg_aspect:
            scaled_h = max_h
            scaled_w = int(scaled_h * bg_aspect)
        else:
            scaled_w = max_w
            scaled_h = int(scaled_w / bg_aspect)

        bx = (sw - scaled_w) // 2
        by = (sh - scaled_h) // 2
        bg_rect = pygame.Rect(bx, by, scaled_w, scaled_h)

        left_x = bx + max(18, int(round(scaled_w * 0.036)))
        top_y = by + max(24, int(round(scaled_h * 0.088)))
        bot_y = by + scaled_h - max(22, int(round(scaled_h * 0.068)))

        header_h = 54
        header_right = self.get_trapezoid_inner_right(bg_rect, top_y + header_h)
        rest_header_rect = pygame.Rect(left_x, top_y, max(160, header_right - left_x), header_h)

        content_top = rest_header_rect.bottom + 12
        avail_h = max(120, bot_y - content_top)
        body_h = int(avail_h * 0.44)
        options_top = content_top + body_h + 26
        options_h = max(84, bot_y - options_top)

        body_right = self.get_trapezoid_inner_right(bg_rect, content_top + body_h)
        rest_body_rect = pygame.Rect(left_x, content_top, max(160, body_right - left_x), body_h)

        opts_right = self.get_trapezoid_inner_right(bg_rect, options_top + options_h)
        rest_options_rect = pygame.Rect(left_x, options_top, max(160, opts_right - left_x), options_h)

        right_x = bx + int(round(scaled_w * 0.655))
        right_w = int(round(scaled_w * 0.285))
        right_y = by + int(round(scaled_h * 0.145))
        right_h = int(round(scaled_h * 0.745))
        rest_right_rect = pygame.Rect(right_x, right_y, right_w, right_h)

        travel_distance = max(0, sh - top_y)
        slide_offset_y = int(round((1.0 - entrance_progress) * travel_distance))

        header_rect = rest_header_rect.move(0, slide_offset_y)
        body_rect = rest_body_rect.move(0, slide_offset_y)
        options_rect = rest_options_rect.move(0, slide_offset_y)
        right_rect = rest_right_rect.move(0, slide_offset_y)

        close_btn_rect = pygame.Rect(bg_rect.right - 36, bg_rect.y + 12, 32, 28)

        return {
            "bg": bg_rect,
            "left_x": left_x,
            "header": header_rect,
            "body": body_rect,
            "rest_body": rest_body_rect,
            "options": options_rect,
            "rest_options": rest_options_rect,
            "right": right_rect,
            "close_btn": close_btn_rect,
            "slide_offset_y": slide_offset_y,
            "progress": entrance_progress,
        }

    def get_option_card_rect(
        self,
        layout: Dict[str, Any],
        index: int,
        scroll_offset: int,
        item_h: int = 38,
    ) -> pygame.Rect:
        """Returns a tapered screen-space rect aligned with the backdrop's diagonal border."""
        options_rect: pygame.Rect = layout["options"]
        rest_options_rect: pygame.Rect = layout["rest_options"]
        bg_rect: pygame.Rect = layout["bg"]

        card_y = (index * item_h) - scroll_offset
        rest_card_bottom_y = rest_options_rect.y + card_y + (item_h - 6)
        right_edge = self.get_trapezoid_inner_right(bg_rect, rest_card_bottom_y)
        width = max(140, right_edge - options_rect.x)

        return pygame.Rect(
            options_rect.x,
            options_rect.y + card_y,
            width,
            item_h - 6,
        )

    @staticmethod
    def wrap_text(text: str, font: pygame.font.Font, max_width: int) -> List[str]:
        """Word-wraps multiline text to fit within ``max_width`` pixels."""
        lines: List[str] = []
        for raw_line in text.split("\n"):
            if not raw_line:
                lines.append("")
                continue
            words = raw_line.split(" ")
            curr: List[str] = []
            for word in words:
                test = " ".join(curr + [word])
                if font.size(test)[0] <= max_width or not curr:
                    curr.append(word)
                else:
                    lines.append(" ".join(curr))
                    curr = [word]
            if curr:
                lines.append(" ".join(curr))
        return lines