"""Single-pass card grid and bounded parchment tooltip renderer for JobBoardView."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import pygame

from ui_core.font_cache import fit_text, wrap_text
from ui_core.frame_context import ColorRGB, FrameContext
from ui_core.tooltip import TooltipCard

__all__ = ["CRT_GLASS_RECT", "JobBoardRenderer"]

#: Playable interior glass bounds inside the 320x180 CRT bezel (x: 28..292, y: 24..156).
CRT_GLASS_RECT: pygame.Rect = pygame.Rect(28, 24, 264, 132)


class JobBoardRenderer:
    """Renders the 6-card job board notebook grid and CRT-clamped hover detail tooltips."""

    def __init__(self) -> None:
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

    # ==========================================================================
    # MICRO CARD FONT CACHE
    # ==========================================================================

    def _get_card_fonts(
        self, frame: FrameContext
    ) -> Tuple[pygame.font.Font, pygame.font.Font, pygame.font.Font, Optional[pygame.font.Font]]:
        """Returns ``(pub_font, line_font, bold_font, pill_font)`` for ``frame``."""
        if not frame.high_res:
            return self._fb_font_card, self._fb_font_card, self._fb_font_card, None

        bucket = max(1, int(round(frame.scale * 10)))
        if bucket != self._cached_card_bucket or self._hr_font_line is None:
            self._cached_card_bucket = bucket
            pub_sz = max(10, int(round(4.6 * frame.scale)))
            line_sz = max(8, int(round(2.3 * frame.scale)))
            pill_sz = max(8, int(round(2.15 * frame.scale)))

            self._hr_font_pub = pygame.font.SysFont("Trebuchet MS", pub_sz, bold=True)
            self._hr_font_line = pygame.font.SysFont("Segoe UI", line_sz)
            self._hr_font_line_bold = pygame.font.SysFont("Segoe UI", line_sz, bold=True)
            self._hr_font_pill = pygame.font.SysFont("Trebuchet MS", pill_sz, bold=True)

        assert self._hr_font_pub is not None
        assert self._hr_font_line is not None
        assert self._hr_font_line_bold is not None
        return (
            self._hr_font_pub,
            self._hr_font_line,
            self._hr_font_line_bold,
            self._hr_font_pill,
        )

    # ==========================================================================
    # HITBOX GEOMETRY & HIT-TESTING
    # ==========================================================================

    @staticmethod
    def get_accept_pill_rect(card_pos: Tuple[int, int]) -> pygame.Rect:
        """Returns the visual bounding rect of the pre-baked top-right green pill."""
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
        """Returns the slot index (``0..5``) whose accept pill contains ``virtual_mouse_pos``."""
        limit = min(len(self.job_grid_slots), available_count)
        for idx in range(limit):
            if self.get_accept_hitbox(self.job_grid_slots[idx]).collidepoint(
                virtual_mouse_pos
            ):
                return idx
        return None

    # ==========================================================================
    # CARD ROW FORMATTING & HOVER TOOLTIP
    # ==========================================================================

    def _build_card_rows(
        self,
        job: Dict[str, Any],
        font_regular: pygame.font.Font,
        max_width: int,
    ) -> List[Tuple[str, ColorRGB, bool]]:
        """Builds the 6 consecutive ruled rows below the card header (``cy+12..35``)."""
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

    def _draw_job_tooltip(self, frame: FrameContext, job: Dict[str, Any]) -> None:
        """Draws a CRT-clamped parchment detail popup for ``job`` via ``TooltipCard``."""
        publisher = str(job.get("publisher", "Daily Quill"))
        genre = str(job.get("genre", "Article")).split("/")[0].strip()
        subgenre = str(job.get("subgenre", "")).strip()
        genre_disp = f"{genre} ({subgenre})" if subgenre else genre
        words = job.get("words", 300)
        pay = job.get("pay", 50)
        topic = str(job.get("topic", job.get("title", "Writing prompt")))
        keywords = job.get("keywords", job.get("rules", {}).get("boost_keywords", []))
        kw_str = f"Keys: {', '.join(str(k) for k in keywords)}" if keywords else ""

        TooltipCard.draw(
            frame,
            anchor_virtual=frame.mouse_pos,
            title=publisher,
            subtitle=f"{genre_disp} | {words}w | ${pay}",
            primary_text=f"Prompt: {topic}",
            secondary_text=kw_str,
            bounds_rect=self.screen_bounds,
            box_w=146,
            border_color=(20, 60, 25),
            title_color=self.color_title,
            secondary_color=self.color_keywords,
        )

    # ==========================================================================
    # SINGLE-PASS DRAW ENTRY POINT
    # ==========================================================================

    def draw(
        self,
        frame: FrameContext,
        available_jobs: List[Dict[str, Any]],
    ) -> None:
        """Renders all visible contract cards and any active hover tooltip in one pass."""
        target = frame.target
        pub_font, line_font, bold_font, pill_font = self._get_card_fonts(frame)
        hovered_job: Optional[Dict[str, Any]] = None
        rule_step = 4.0

        for i, pos in enumerate(self.job_grid_slots):
            if i >= len(available_jobs):
                break

            job = available_jobs[i]
            cx, cy = pos
            card_rect = pygame.Rect(cx, cy, self.card_w, self.card_h)

            if card_rect.collidepoint(frame.mouse_pos):
                hovered_job = job

            # 1. Top-right green accept pill (cx+49, cy+3, 11, 5) highlight & "GET" label
            pill_s = frame.project_rect(self.get_accept_pill_rect(pos))
            if self.get_accept_hitbox(pos).collidepoint(frame.mouse_pos):
                if frame.high_res:
                    pygame.draw.rect(
                        target,
                        (125, 240, 135),
                        pill_s.inflate(2, 2),
                        width=frame.border_w,
                        border_radius=max(2, int(0.8 * frame.scale)),
                    )
                else:
                    pygame.draw.rect(target, (125, 240, 135), pill_s, width=1)

            if pill_font is not None:
                pill_lbl = pill_font.render("GET", True, (235, 255, 235))
                px_lbl = pill_s.x + (pill_s.width - pill_lbl.get_width()) // 2
                py_lbl = pill_s.y + (pill_s.height - pill_lbl.get_height()) // 2
                target.blit(pill_lbl, (px_lbl, py_lbl))

            # 2. Publisher Header between top-left icon square and accept pill
            pub_sx = frame.sx(cx + 13.0)
            pub_max_sw = frame.sw(35.0)
            publisher = str(job.get("publisher", "Daily Quill"))
            short_pub = fit_text(publisher, pub_font, pub_max_sw, ellipsis=False)
            pub_surf = pub_font.render(short_pub, frame.antialias, self.color_title)
            if frame.high_res:
                header_top_s = frame.sy(cy + 3.0)
                header_h_s = frame.sh(8.0)
                pub_sy = header_top_s + max(0, (header_h_s - pub_surf.get_height()) // 2)
            else:
                pub_sy = cy + 3
            target.blit(pub_surf, (pub_sx, pub_sy))

            # 3. Six Consecutive Ruled Rows right of card vertical margin (cx+7)
            body_sx = frame.sx(cx + 9.0)
            body_max_sw = frame.sw(51.5) if frame.high_res else 51
            card_rows = self._build_card_rows(job, line_font, body_max_sw)

            for r_idx, (row_text, row_color, is_bold) in enumerate(card_rows):
                if not row_text:
                    continue

                if not frame.high_res:
                    target.blit(
                        line_font.render(row_text, False, row_color),
                        (body_sx, cy + 12 + (r_idx * 4)),
                    )
                    continue

                gap_top_s = frame.sy(cy + 12.0 + (r_idx * rule_step))
                gap_bot_s = frame.sy(cy + 15.0 + (r_idx * rule_step))
                gap_h_s = max(1, gap_bot_s - gap_top_s)

                if r_idx == 1:
                    words_part = f"{job.get('words', 300)}w | "
                    pay_part = f"Pay: ${job.get('pay', 50)}"
                    s_w = line_font.render(words_part, True, self.color_spec)
                    s_p = bold_font.render(pay_part, True, self.color_pay)
                    if s_w.get_width() + s_p.get_width() <= body_max_sw:
                        ry = gap_top_s + (gap_h_s - s_p.get_height()) // 2
                        target.blit(s_w, (body_sx, ry))
                        target.blit(s_p, (body_sx + s_w.get_width(), ry))
                        continue

                font_to_use = bold_font if is_bold else line_font
                txt_surf = font_to_use.render(row_text, True, row_color)
                ry = gap_top_s + (gap_h_s - txt_surf.get_height()) // 2
                target.blit(txt_surf, (body_sx, ry))

        if hovered_job is not None:
            self._draw_job_tooltip(frame, hovered_job)