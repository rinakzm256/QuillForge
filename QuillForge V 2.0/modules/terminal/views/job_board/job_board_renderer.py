"""Dual-pass card grid and bounded parchment tooltip renderer for JobBoardView.

Single Responsibility:
    Owns the 62x37 index card grid geometry inside ``job_view.png``, top-right
    accept pill hitboxes, notebook ink palette, scale-bucketed micro ``SysFont``
    caching, Pass 1 (320x180) + Pass 2 (1:1 native) card rendering, and
    CRT-clamped hover detail tooltips.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import pygame

from ...core import (
    CRT_GLASS_RECT,
    ColorRGB,
    RenderContext,
    fit_text,
    get_font_cache,
    wrap_text,
)

__all__ = ["JobBoardRenderer"]


class JobBoardRenderer:
    """Renders the 6-card job board notebook grid and hover detail tooltips.

    Attributes:
        card_w (int): Width of each pre-baked index card in virtual pixels (`62`).
        card_h (int): Height of each pre-baked index card in virtual pixels (`37`).
        job_grid_slots (List[Tuple[int, int]]): Top-left `(x, y)` coordinates of
            the 6 index card slots in ``job_view.png``.
        screen_bounds (pygame.Rect): Inner CRT glass rectangle used to clamp hover tooltips.
        color_title (ColorRGB): Deep forest ink color for publisher headers.
        color_spec (ColorRGB): Slate ink color for genre and word-count metadata.
        color_pay (ColorRGB): Emerald ink color for contract payout values.
        color_prompt (ColorRGB): Charcoal ink color for wrapped prompt descriptions.
        color_keywords (ColorRGB): Cobalt ink color for boost keyword hints.
    """

    # ==========================================================================
    # INITIALIZATION & FONT CACHE
    # ==========================================================================

    def __init__(self) -> None:
        """Initializes card grid coordinates, ink colors, and Pass 1/Pass 2 font caches."""
        # Exact pixel-measured top-left coordinates of the 6 index cards in job_view.png (320x180)
        self.card_w: int = 62
        self.card_h: int = 37
        self.job_grid_slots: List[Tuple[int, int]] = [
            (47, 50), (136, 50), (222, 50),
            (47, 98), (136, 98), (222, 98),
        ]

        # Inner CRT glass bounds on 320x180 canvas for tooltip clamping
        self.screen_bounds: pygame.Rect = CRT_GLASS_RECT.copy()

        # Fallback low-res pixel fonts for 320x180 rendering (antialias=False)
        pygame.font.init()
        self._fb_font_card: pygame.font.Font = pygame.font.Font(None, 8)
        self._fb_font_tip_title: pygame.font.Font = pygame.font.Font(None, 11)
        self._fb_font_tip_body: pygame.font.Font = pygame.font.Font(None, 9)

        # Cached card-specific micro SysFonts keyed by integer scale bucket (`round(scale * 10)`)
        self._cached_card_bucket: int = -1
        self._hr_font_pub: Optional[pygame.font.Font] = None
        self._hr_font_line: Optional[pygame.font.Font] = None
        self._hr_font_line_bold: Optional[pygame.font.Font] = None
        self._hr_font_pill: Optional[pygame.font.Font] = None

        # Notebook ink palette
        self.color_title: ColorRGB = (10, 45, 15)
        self.color_spec: ColorRGB = (45, 60, 72)
        self.color_pay: ColorRGB = (0, 110, 30)
        self.color_prompt: ColorRGB = (22, 26, 30)
        self.color_keywords: ColorRGB = (0, 82, 142)

    def _ensure_card_fonts(self, scale: float) -> None:
        """Lazily builds and caches micro SysFonts sized to fit inside 3px ruled card gaps.

        Args:
            scale: Active viewport upscale factor mapping 320x180 virtual pixels to screen space.
        """
        bucket = max(1, int(round(scale * 10)))
        if bucket == self._cached_card_bucket and self._hr_font_line is not None:
            return

        self._cached_card_bucket = bucket
        pub_sz = max(10, int(round(4.6 * scale)))  # 2x the 2.3 * scale body line height
        line_sz = max(8, int(round(2.3 * scale)))
        pill_sz = max(8, int(round(2.15 * scale)))

        self._hr_font_pub = pygame.font.SysFont("Trebuchet MS", pub_sz, bold=True)
        self._hr_font_line = pygame.font.SysFont("Segoe UI", line_sz)
        self._hr_font_line_bold = pygame.font.SysFont("Segoe UI", line_sz, bold=True)
        self._hr_font_pill = pygame.font.SysFont("Trebuchet MS", pill_sz, bold=True)

    # ==========================================================================
    # HITBOX GEOMETRY & HIT-TESTING
    # ==========================================================================

    @staticmethod
    def get_accept_pill_rect(card_pos: Tuple[int, int]) -> pygame.Rect:
        """Returns the exact visual bounding rect of the pre-baked top-right green pill."""
        return pygame.Rect(card_pos[0] + 49, card_pos[1] + 3, 11, 5)

    @staticmethod
    def get_accept_hitbox(card_pos: Tuple[int, int]) -> pygame.Rect:
        """Returns a slightly padded click hitbox around the top-right accept pill."""
        return pygame.Rect(card_pos[0] + 46, card_pos[1] + 1, 16, 10)

    def hit_test_accept_pill(
        self,
        virtual_mouse_pos: Tuple[int, int],
        available_count: int,
    ) -> Optional[int]:
        """Returns the slot index (`0..5`) whose accept pill contains ``virtual_mouse_pos``."""
        limit = min(len(self.job_grid_slots), available_count)
        for idx in range(limit):
            if self.get_accept_hitbox(self.job_grid_slots[idx]).collidepoint(virtual_mouse_pos):
                return idx
        return None

    # ==========================================================================
    # CARD ROW LAYOUT & HOVER TOOLTIP
    # ==========================================================================

    def _build_card_rows(
        self,
        job: Dict[str, Any],
        font_regular: pygame.font.Font,
        max_width: int,
    ) -> List[Tuple[str, ColorRGB, bool]]:
        """Builds all 6 consecutive ruled rows below the card icon (`cy+12` through `cy+35`).

        Layout:
            - Row 0 (`cy+12..15`): Genre / Subgenre
            - Row 1 (`cy+16..19`): Word Target | Payout
            - Rows 2..5 (`cy+20..35`): Wrapped prompt description (3-4 lines) + keywords

        Args:
            job: Contract dictionary to format.
            font_regular: Active measurement font for line wrapping and truncation.
            max_width: Maximum horizontal line width in pixels.

        Returns:
            Ordered list of ``(text, rgb_color, is_bold)`` tuples for the 6 card rows.
        """
        genre = str(job.get("genre", "Article")).split("/")[0].strip()
        subgenre = str(job.get("subgenre", "")).strip()
        genre_label = f"{genre} ({subgenre})" if subgenre else genre
        row0 = (
            fit_text(genre_label, font_regular, max_width, ellipsis=True),
            self.color_spec,
            False,
        )

        words = job.get("words", 300)
        pay = job.get("pay", 50)
        row1 = (
            fit_text(f"{words}w  |  Pay: ${pay}", font_regular, max_width, ellipsis=False),
            self.color_pay,
            True,
        )

        topic = str(job.get("topic", job.get("title", "Writing prompt"))).strip()
        keywords = job.get("keywords", job.get("rules", {}).get("boost_keywords", []))
        wrapped_topic = wrap_text(topic, font_regular, max_width)

        rows: List[Tuple[str, ColorRGB, bool]] = [row0, row1]
        desc_slots = 3 if keywords else 4

        for idx in range(desc_slots):
            if idx < len(wrapped_topic):
                line_txt = wrapped_topic[idx]
                if idx == desc_slots - 1 and len(wrapped_topic) > desc_slots:
                    overflow = " ".join(wrapped_topic[desc_slots:])
                    line_txt = fit_text(
                        f"{line_txt} {overflow}",
                        font_regular,
                        max_width,
                        ellipsis=True,
                    )
                else:
                    line_txt = fit_text(line_txt, font_regular, max_width, ellipsis=True)
                rows.append((line_txt, self.color_prompt, False))
            elif keywords:
                rows.append(("", self.color_prompt, False))

        if keywords:
            kw_text = f"Keys: {', '.join(str(k) for k in keywords)}"
            rows.append(
                (
                    fit_text(kw_text, font_regular, max_width, ellipsis=True),
                    self.color_keywords,
                    False,
                )
            )

        return rows

    def _render_hover_tooltip(
        self,
        surface: pygame.Surface,
        job: Dict[str, Any],
        ctx: RenderContext,
    ) -> None:
        """Draws a bounded parchment detail popup for ``job`` clamped inside ``screen_bounds``.

        Args:
            surface: Target Pygame surface (320x180 virtual or native display).
            job: Hovered contract dictionary.
            ctx: Active ``RenderContext`` carrying projection scale and mouse state.
        """
        fonts = get_font_cache()
        if ctx.high_res:
            title_font = fonts.get("heading", ctx)
            body_font = fonts.get("small", ctx)
        else:
            title_font = self._fb_font_tip_title
            body_font = self._fb_font_tip_body

        publisher = str(job.get("publisher", "Daily Quill"))
        genre = str(job.get("genre", "Article")).split("/")[0].strip()
        subgenre = str(job.get("subgenre", "")).strip()
        genre_disp = f"{genre} ({subgenre})" if subgenre else genre
        words = job.get("words", 300)
        pay = job.get("pay", 50)
        topic = str(job.get("topic", job.get("title", "Writing prompt")))
        keywords = job.get("keywords", job.get("rules", {}).get("boost_keywords", []))

        tooltip_w = ctx.sw(146) if ctx.high_res else 136
        pad = max(6, int(3.5 * ctx.scale)) if ctx.high_res else 4
        inner_w = tooltip_w - (pad * 2)
        line_h = body_font.get_linesize() if ctx.high_res else 8

        wrapped_topic = wrap_text(f"Prompt: {topic}", body_font, inner_w)
        kw_str = f"Keys: {', '.join(str(k) for k in keywords)}" if keywords else ""
        wrapped_kw = wrap_text(kw_str, body_font, inner_w) if kw_str else []

        title_h = title_font.get_linesize() if ctx.high_res else 9
        header_h = (title_h + line_h + max(4, int(1.5 * ctx.scale))) if ctx.high_res else 20
        prompt_h = len(wrapped_topic) * line_h
        kw_h = (
            (len(wrapped_kw) * line_h) + (max(3, ctx.sh(1)) if ctx.high_res else 2)
            if wrapped_kw
            else 0
        )
        tooltip_h = header_h + prompt_h + kw_h + (pad * 2)

        smx = ctx.sx(ctx.mouse_pos[0])
        smy = ctx.sy(ctx.mouse_pos[1])
        px = smx + (ctx.sw(6) if ctx.high_res else 8)
        py = smy + (ctx.sh(6) if ctx.high_res else 8)

        # Clamp tooltip rectangle inside inner CRT glass boundaries
        min_x = ctx.sx(self.screen_bounds.left + 2)
        max_x = ctx.sx(self.screen_bounds.right - 2)
        min_y = ctx.sy(self.screen_bounds.top + 2)
        max_y = ctx.sy(self.screen_bounds.bottom - 2)

        if px + tooltip_w > max_x:
            px = smx - tooltip_w - (ctx.sw(5) if ctx.high_res else 6)
        if py + tooltip_h > max_y:
            py = smy - tooltip_h - (ctx.sh(5) if ctx.high_res else 6)

        px = max(min_x, min(px, max_x - tooltip_w))
        py = max(min_y, min(py, max_y - tooltip_h))

        box_rect = pygame.Rect(px, py, tooltip_w, tooltip_h)
        shadow_offset = max(2, int(0.8 * ctx.scale)) if ctx.high_res else 1

        shadow_surf = pygame.Surface(box_rect.size, pygame.SRCALPHA)
        shadow_surf.fill((0, 0, 0, 115))
        surface.blit(shadow_surf, (px + shadow_offset, py + shadow_offset))

        pygame.draw.rect(surface, (252, 250, 242), box_rect, border_radius=ctx.inner_radius)
        pygame.draw.rect(
            surface,
            (20, 60, 25),
            box_rect,
            width=ctx.border_w,
            border_radius=ctx.inner_radius,
        )

        cx = px + pad
        cy = py + pad

        fitted_pub = fit_text(publisher, title_font, inner_w, ellipsis=True)
        surface.blit(title_font.render(fitted_pub, ctx.antialias, self.color_title), (cx, cy))
        cy += title_h

        sub_str = fit_text(
            f"{genre_disp} | {words}w | ${pay}",
            body_font,
            inner_w,
            ellipsis=True,
        )
        surface.blit(body_font.render(sub_str, ctx.antialias, self.color_pay), (cx, cy))
        cy += line_h + (max(2, int(0.6 * ctx.scale)) if ctx.high_res else 0)

        pygame.draw.line(
            surface,
            (180, 200, 185),
            (cx, cy),
            (px + tooltip_w - pad, cy),
            width=ctx.divider_w,
        )
        cy += max(2, int(0.8 * ctx.scale)) if ctx.high_res else 3

        for t_line in wrapped_topic:
            surface.blit(body_font.render(t_line, ctx.antialias, self.color_prompt), (cx, cy))
            cy += line_h

        if wrapped_kw:
            cy += max(2, int(0.6 * ctx.scale)) if ctx.high_res else 2
            for k_line in wrapped_kw:
                surface.blit(
                    body_font.render(k_line, ctx.antialias, self.color_keywords), (cx, cy)
                )
                cy += line_h

    # ==========================================================================
    # MAIN DUAL-PASS DRAW ENTRY POINT
    # ==========================================================================

    def draw(
        self,
        surface: pygame.Surface,
        ctx: RenderContext,
        available_jobs: List[Dict[str, Any]],
    ) -> None:
        """Renders all visible contract cards and any active hover tooltip.

        Args:
            surface: Target Pygame surface (320x180 virtual or native display).
            ctx: Active ``RenderContext`` specifying pass resolution and mouse position.
            available_jobs: Up to 6 active contract dictionaries to draw onto the grid.
        """
        if ctx.high_res:
            self._ensure_card_fonts(ctx.scale)
            assert self._hr_font_pub is not None
            assert self._hr_font_line is not None
            assert self._hr_font_line_bold is not None
            assert self._hr_font_pill is not None
            pub_font = self._hr_font_pub
            line_font = self._hr_font_line
            bold_font = self._hr_font_line_bold
        else:
            pub_font = self._fb_font_card
            line_font = self._fb_font_card
            bold_font = self._fb_font_card

        hovered_job: Optional[Dict[str, Any]] = None
        rule_step = 4.0

        for i, pos in enumerate(self.job_grid_slots):
            if i >= len(available_jobs):
                break

            job = available_jobs[i]
            cx, cy = pos
            card_rect = pygame.Rect(cx, cy, self.card_w, self.card_h)

            if card_rect.collidepoint(ctx.mouse_pos):
                hovered_job = job

            # 1. Top-right green accept pill (cx+49, cy+3, 11, 5) highlight & "GET" label
            pill_v = self.get_accept_pill_rect(pos)
            pill_s = ctx.project_rect(pill_v)
            if self.get_accept_hitbox(pos).collidepoint(ctx.mouse_pos):
                if ctx.high_res:
                    pygame.draw.rect(
                        surface,
                        (125, 240, 135),
                        pill_s.inflate(2, 2),
                        width=ctx.border_w,
                        border_radius=max(2, int(0.8 * ctx.scale)),
                    )
                else:
                    pygame.draw.rect(surface, (125, 240, 135), pill_s, width=1)

            if ctx.high_res and self._hr_font_pill is not None:
                pill_lbl = self._hr_font_pill.render("GET", True, (235, 255, 235))
                px_lbl = pill_s.x + (pill_s.width - pill_lbl.get_width()) // 2
                py_lbl = pill_s.y + (pill_s.height - pill_lbl.get_height()) // 2
                surface.blit(pill_lbl, (px_lbl, py_lbl))

            # 2. Publisher Header between top-left icon square (cx+3..11) and pill (cx+49)
            pub_sx = ctx.sx(cx + 13.0)
            pub_max_sw = ctx.sw(35.0)
            publisher = str(job.get("publisher", "Daily Quill"))
            short_pub = fit_text(publisher, pub_font, pub_max_sw, ellipsis=False)
            pub_surf = pub_font.render(short_pub, ctx.antialias, self.color_title)
            if ctx.high_res:
                header_top_s = ctx.sy(cy + 3.0)
                header_h_s = ctx.sh(8.0)
                pub_sy = header_top_s + max(0, (header_h_s - pub_surf.get_height()) // 2)
            else:
                pub_sy = cy + 3
            surface.blit(pub_surf, (pub_sx, pub_sy))

            # 3. Six Consecutive Clean Ruled Gaps right of the vertical red margin (cx+7)
            body_sx = ctx.sx(cx + 9.0)
            body_max_sw = ctx.sw(51.5) if ctx.high_res else 51
            card_rows = self._build_card_rows(job, line_font, body_max_sw)

            for r_idx, (row_text, row_color, is_bold) in enumerate(card_rows):
                if not row_text:
                    continue

                if not ctx.high_res:
                    surface.blit(
                        line_font.render(row_text, False, row_color),
                        (body_sx, cy + 12 + (r_idx * 4)),
                    )
                    continue

                gap_top_s = ctx.sy(cy + 12.0 + (r_idx * rule_step))
                gap_bot_s = ctx.sy(cy + 15.0 + (r_idx * rule_step))
                gap_h_s = max(1, gap_bot_s - gap_top_s)

                if r_idx == 1:
                    # Dual-styled row: Word count in slate + Pay in bold green
                    words_part = f"{job.get('words', 300)}w | "
                    pay_part = f"Pay: ${job.get('pay', 50)}"
                    s_w = line_font.render(words_part, True, self.color_spec)
                    s_p = bold_font.render(pay_part, True, self.color_pay)
                    if s_w.get_width() + s_p.get_width() <= body_max_sw:
                        ry = gap_top_s + (gap_h_s - s_p.get_height()) // 2
                        surface.blit(s_w, (body_sx, ry))
                        surface.blit(s_p, (body_sx + s_w.get_width(), ry))
                        continue

                font_to_use = bold_font if is_bold else line_font
                txt_surf = font_to_use.render(row_text, True, row_color)
                ry = gap_top_s + (gap_h_s - txt_surf.get_height()) // 2
                surface.blit(txt_surf, (body_sx, ry))

        if hovered_job:
            self._render_hover_tooltip(surface, hovered_job, ctx)