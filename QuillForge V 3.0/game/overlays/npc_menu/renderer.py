"""Renders the NPC modal backdrop, splash pane, dialogue speech panel, and option cards."""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import pygame

from domain.npc import NPCMenuSession
from game.overlays.npc_menu.layout import NPCMenuLayoutEngine

__all__ = ["NPCMenuRenderer"]


class NPCMenuRenderer:
    """Renders the NPC modal backdrop, splash pane, dialogue speech panel, and option cards."""

    NATIVE_W: int = 320
    NATIVE_H: int = 180

    def __init__(self, layout_engine: NPCMenuLayoutEngine) -> None:
        self._layout_engine = layout_engine
        pygame.font.init()
        self.font_header = pygame.font.SysFont("Trebuchet MS", 20, bold=True)
        self.font_title = pygame.font.SysFont("Trebuchet MS", 14, bold=True)
        self.font_body = pygame.font.SysFont("Segoe UI", 13, bold=True)
        self.font_small = pygame.font.SysFont("Segoe UI", 11, bold=True)
        self.font_text = pygame.font.SysFont("Georgia", 15)

    def render(
        self,
        surface: pygame.Surface,
        layout: Dict[str, Any],
        session: NPCMenuSession,
        backdrop_frame: Optional[pygame.Surface],
        splash_surface: Optional[pygame.Surface],
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        mx, my = virtual_mouse_pos
        bg_rect: pygame.Rect = layout["bg"]
        close_btn_rect: pygame.Rect = layout["close_btn"]

        # Dim world underneath
        dim_mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        dim_mask.fill((0, 0, 0, 145))
        surface.blit(dim_mask, (0, 0))

        # 320x180 animated backdrop (or procedural fallback)
        if backdrop_frame is not None:
            scaled_bg = pygame.transform.scale(backdrop_frame, bg_rect.size)
            surface.blit(scaled_bg, bg_rect.topleft)
        else:
            pygame.draw.rect(surface, (186, 168, 178), bg_rect, border_radius=8)
            pygame.draw.rect(surface, (46, 78, 50), bg_rect, width=4, border_radius=8)

        # Foreground layers (rising in lockstep with backdrop)
        self._render_right_pane(surface, layout, splash_surface)
        self._render_left_pane(surface, layout, session, virtual_mouse_pos)

        # Close [X] button on top
        close_hover = close_btn_rect.collidepoint(mx, my)
        close_bg = (190, 50, 50) if close_hover else (130, 40, 40)
        pygame.draw.rect(surface, close_bg, close_btn_rect, border_radius=4)
        pygame.draw.rect(surface, (230, 110, 110), close_btn_rect, width=1, border_radius=4)
        x_lbl = self.font_body.render("X", True, (255, 255, 255))
        xx = close_btn_rect.x + (close_btn_rect.width - x_lbl.get_width()) // 2
        xy = close_btn_rect.y + (close_btn_rect.height - x_lbl.get_height()) // 2
        surface.blit(x_lbl, (xx, xy))

    def _render_left_pane(
        self,
        surface: pygame.Surface,
        layout: Dict[str, Any],
        session: NPCMenuSession,
        virtual_mouse_pos: Tuple[int, int],
    ) -> None:
        mx, my = virtual_mouse_pos
        bg_rect: pygame.Rect = layout["bg"]
        header_rect: pygame.Rect = layout["header"]
        body_rect: pygame.Rect = layout["body"]
        rest_body_rect: pygame.Rect = layout["rest_body"]
        options_rect: pygame.Rect = layout["options"]
        slide_offset_y: int = layout["slide_offset_y"]

        # 1. NPC Name, Role Pill & Wallet Badge
        name_surf = self.font_header.render(session.npc_name, True, (34, 24, 30))
        surface.blit(name_surf, (header_rect.x, header_rect.y))

        if session.npc_title:
            title_lbl = self.font_small.render(session.npc_title.upper(), True, (242, 236, 224))
            pill_w = title_lbl.get_width() + 14
            pill_h = title_lbl.get_height() + 4
            pill_rect = pygame.Rect(header_rect.x, header_rect.y + 26, pill_w, pill_h)
            pygame.draw.rect(surface, (68, 56, 66), pill_rect, border_radius=4)
            pygame.draw.rect(surface, (124, 106, 118), pill_rect, width=1, border_radius=4)
            surface.blit(title_lbl, (pill_rect.x + 7, pill_rect.y + 2))

        wallet_str = f"Wallet: ${session.get_wallet_balance():,}"
        wallet_lbl = self.font_body.render(wallet_str, True, (28, 92, 42))
        w_pill_w = wallet_lbl.get_width() + 26
        w_pill_h = wallet_lbl.get_height() + 8
        w_pill_rect = pygame.Rect(
            header_rect.right - w_pill_w,
            header_rect.y + 4,
            w_pill_w,
            w_pill_h,
        )
        pygame.draw.rect(surface, (238, 233, 220), w_pill_rect, border_radius=12)
        pygame.draw.rect(surface, (76, 118, 78), w_pill_rect, width=1, border_radius=12)
        coin_center = (w_pill_rect.x + 12, w_pill_rect.centery)
        pygame.draw.circle(surface, (218, 168, 42), coin_center, 5)
        pygame.draw.circle(surface, (148, 108, 22), coin_center, 5, width=1)
        surface.blit(wallet_lbl, (w_pill_rect.x + 21, w_pill_rect.y + 4))

        rule_y = header_rect.bottom - 1
        pygame.draw.line(surface, (96, 82, 92), (header_rect.x, rule_y), (header_rect.right, rule_y), 2)
        diamond = [
            (header_rect.x + 4, rule_y),
            (header_rect.x + 8, rule_y - 3),
            (header_rect.x + 12, rule_y),
            (header_rect.x + 8, rule_y + 3),
        ]
        pygame.draw.polygon(surface, (46, 78, 50), diamond)

        # 2. Trapezoid-Aligned Dialogue Speech Panel
        top_right_x = self._layout_engine.get_trapezoid_inner_right(bg_rect, rest_body_rect.top)
        bot_right_x = self._layout_engine.get_trapezoid_inner_right(bg_rect, rest_body_rect.bottom)
        speech_poly = [
            (body_rect.left, body_rect.top),
            (top_right_x, body_rect.top),
            (bot_right_x, body_rect.bottom),
            (body_rect.left, body_rect.bottom),
        ]

        poly_bounds = pygame.Rect(
            body_rect.left,
            body_rect.top,
            max(1, top_right_x - body_rect.left),
            max(1, body_rect.height),
        )
        speech_layer = pygame.Surface(poly_bounds.size, pygame.SRCALPHA)
        local_poly = [(px - poly_bounds.x, py - poly_bounds.y) for px, py in speech_poly]
        pygame.draw.polygon(speech_layer, (238, 232, 224, 155), local_poly)
        surface.blit(speech_layer, poly_bounds.topleft)
        pygame.draw.polygon(surface, (112, 96, 106), speech_poly, width=2)

        pygame.draw.line(
            surface,
            (46, 78, 50),
            (body_rect.left + 2, body_rect.top + 4),
            (body_rect.left + 2, body_rect.bottom - 4),
            3,
        )

        body_text = session.get_active_body_text()
        text_pad_x = 14
        text_pad_y = 12
        text_inner_w = max(80, (bot_right_x - body_rect.left) - (text_pad_x * 2))
        text_inner_h = max(24, body_rect.height - (text_pad_y * 2))

        line_h = 22
        wrapped_lines = self._layout_engine.wrap_text(body_text, self.font_text, text_inner_w)
        total_text_h = len(wrapped_lines) * line_h
        max_text_scroll = max(0, total_text_h - text_inner_h)
        session.text_scroll_offset = max(0, min(session.text_scroll_offset, max_text_scroll))

        text_clip = pygame.Surface((text_inner_w, text_inner_h), pygame.SRCALPHA)
        for i, line_str in enumerate(wrapped_lines):
            ly = (i * line_h) - session.text_scroll_offset
            if -line_h <= ly <= text_inner_h:
                color = (34, 104, 48) if line_str.startswith("[") else (38, 30, 34)
                line_surf = self.font_text.render(line_str, True, color)
                text_clip.blit(line_surf, (0, ly))
        surface.blit(text_clip, (body_rect.left + text_pad_x, body_rect.top + text_pad_y))

        # 3. Section Divider
        sec_y = options_rect.y - 18
        sec_right_x = self._layout_engine.get_trapezoid_inner_right(bg_rect, sec_y - slide_offset_y)
        sec_lbl = self.font_small.render("CHOOSE A RESPONSE", True, (74, 62, 70))
        surface.blit(sec_lbl, (options_rect.x + 2, sec_y))
        line_start_x = options_rect.x + sec_lbl.get_width() + 10
        if sec_right_x > line_start_x + 12:
            pygame.draw.line(
                surface,
                (118, 102, 112),
                (line_start_x, sec_y + sec_lbl.get_height() // 2),
                (sec_right_x, sec_y + sec_lbl.get_height() // 2),
                1,
            )

        # 4. Tapered Polymorphic Option Cards
        item_h = 38
        total_opts_h = len(session.options) * item_h
        max_opt_scroll = max(0, total_opts_h - options_rect.height)
        session.options_scroll_offset = max(0, min(session.options_scroll_offset, max_opt_scroll))

        for idx, opt in enumerate(session.options):
            card_y_rel = (idx * item_h) - session.options_scroll_offset
            if card_y_rel < -item_h or card_y_rel > options_rect.height:
                continue

            card_rect = self._layout_engine.get_option_card_rect(
                layout, idx, session.options_scroll_offset, item_h=item_h
            )
            is_hovered = card_rect.collidepoint(mx, my) and layout["progress"] >= 0.95
            if is_hovered:
                session.selected_option_idx = idx
            is_selected = idx == session.selected_option_idx

            if not opt.enabled:
                bg_col = (196, 186, 190, 150)
                border_col = (138, 126, 134, 190)
                txt_col = (112, 104, 110)
                accent_col = (140, 130, 136)
            elif is_hovered or is_selected:
                bg_col = (248, 242, 232, 242)
                border_col = (46, 78, 50, 255)
                txt_col = (28, 22, 24)
                accent_col = (46, 78, 50)
            else:
                bg_col = (232, 224, 214, 205)
                border_col = (116, 100, 110, 215)
                txt_col = (44, 36, 40)
                accent_col = (128, 110, 120)

            card_surf = pygame.Surface((card_rect.width, card_rect.height), pygame.SRCALPHA)
            local_rect = pygame.Rect(0, 0, card_rect.width, card_rect.height)

            pygame.draw.rect(surface, (42, 34, 40, 65), card_rect.move(2, 2), border_radius=5)
            pygame.draw.rect(card_surf, bg_col, local_rect, border_radius=5)
            pygame.draw.rect(
                card_surf,
                border_col,
                local_rect,
                width=2 if (is_hovered or is_selected) else 1,
                border_radius=5,
            )

            bar_rect = pygame.Rect(0, 0, 5, card_rect.height)
            pygame.draw.rect(
                card_surf,
                accent_col,
                bar_rect,
                border_top_left_radius=5,
                border_bottom_left_radius=5,
            )

            prefix_str = "▸ " if (is_hovered or is_selected) else "• "
            lbl_surf = self.font_body.render(f"{prefix_str}{opt.label}", True, txt_col)
            ly = (card_rect.height - lbl_surf.get_height()) // 2
            card_surf.blit(lbl_surf, (12, ly))

            right_cursor = card_rect.width - 10
            if idx < 9:
                key_lbl = self.font_small.render(f"{idx + 1}", True, (74, 66, 70))
                badge_w = max(18, key_lbl.get_width() + 8)
                badge_h = key_lbl.get_height() + 2
                badge_rect = pygame.Rect(
                    right_cursor - badge_w,
                    (card_rect.height - badge_h) // 2,
                    badge_w,
                    badge_h,
                )
                pygame.draw.rect(card_surf, (212, 202, 194, 210), badge_rect, border_radius=3)
                pygame.draw.rect(card_surf, (142, 130, 126, 220), badge_rect, width=1, border_radius=3)
                card_surf.blit(
                    key_lbl,
                    (
                        badge_rect.x + (badge_rect.width - key_lbl.get_width()) // 2,
                        badge_rect.y + (badge_rect.height - key_lbl.get_height()) // 2,
                    ),
                )
                right_cursor = badge_rect.x - 8

            if opt.sublabel:
                sub_col = (34, 104, 48) if opt.enabled else (155, 62, 54)
                sub_surf = self.font_small.render(opt.sublabel, True, sub_col)
                sy = (card_rect.height - sub_surf.get_height()) // 2
                card_surf.blit(sub_surf, (right_cursor - sub_surf.get_width(), sy))

            surface.blit(card_surf, card_rect.topleft)

    def _render_right_pane(
        self,
        surface: pygame.Surface,
        layout: Dict[str, Any],
        splash_surface: Optional[pygame.Surface],
    ) -> None:
        """Renders 320x180 full-canvas splash art at 1:1 alignment or aspect-fits portraits."""
        if splash_surface is None:
            return

        bg_rect: pygame.Rect = layout["bg"]
        right_rect: pygame.Rect = layout["right"]
        slide_offset_y: int = layout["slide_offset_y"]

        sw, sh = splash_surface.get_size()
        if sw <= 0 or sh <= 0:
            return

        is_full_canvas = (sw % self.NATIVE_W == 0) and (sh % self.NATIVE_H == 0)
        if is_full_canvas:
            scaled_splash = pygame.transform.scale(splash_surface, bg_rect.size)
            surface.blit(scaled_splash, (bg_rect.x, bg_rect.y + slide_offset_y))
            return

        scale = min(right_rect.width / sw, right_rect.height / sh)
        scaled_w = max(1, int(round(sw * scale)))
        scaled_h = max(1, int(round(sh * scale)))
        scaled_splash = pygame.transform.smoothscale(splash_surface, (scaled_w, scaled_h))

        draw_x = right_rect.x + (right_rect.width - scaled_w) // 2
        draw_y = right_rect.y + (right_rect.height - scaled_h) // 2
        surface.blit(scaled_splash, (draw_x, draw_y))