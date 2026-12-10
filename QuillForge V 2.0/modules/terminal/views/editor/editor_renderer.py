"""Dual-pass typography, layout projection, and widget renderer for `EditorView`.

`EditorRenderer` isolates all Pygame drawing and font-caching logic from `EditorView`
and `ManuscriptBuffer`. It supports two rendering passes over the 320x180 CRT notebook
artwork (`editor_view.png`):
    * Pass 2 (`render_high_res`): Projects virtual coordinates into native window space
      and draws anti-aliased `Georgia`, `Segoe UI`, and `Trebuchet MS` typography aligned
      flush with the ruled lines at 1:1 display pixel density.
    * Pass 1 (`render_fallback`): Renders crisp bitmap typography directly onto the
      320x180 virtual surface when invoked standalone without a high-res overlay pass.

EventBus Subscriptions / Emissions:
    None (pure rendering helper owned by `EditorView`).
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Optional, Tuple

import pygame

from .text_buffer import wrap_text_with_indices

if TYPE_CHECKING:
    from .editor_view import EditorView

__all__ = ["EditorRenderer"]


class EditorRenderer:
    """Manages font scaling, ruled-line baseline alignment, and dual-pass rendering.

    Attributes:
        font: Fallback 320x180 bitmap body font.
        font_bold: Fallback 320x180 bitmap bold font.
        font_title: Fallback 320x180 bitmap header font.
        font_tab: Fallback 320x180 bitmap chip/button label font.
        last_scale: Most recent viewport upscale factor passed to `ensure_high_res_fonts`.
        cached_font_scale: Integer scale bucket (`round(scale * 10)`) for font caching.
        hr_font: Scaled anti-aliased `Georgia` font for manuscript and prompt lines.
        hr_font_bold: Scaled anti-aliased `Segoe UI` bold font for word counters.
        hr_font_title: Scaled anti-aliased `Trebuchet MS` bold font for header rows.
        hr_font_tab: Scaled anti-aliased `Trebuchet MS` bold font for chips and buttons.
    """

    def __init__(
        self,
        font: Optional[pygame.font.Font] = None,
        font_bold: Optional[pygame.font.Font] = None,
        font_title: Optional[pygame.font.Font] = None,
    ) -> None:
        """Initializes fallback bitmap fonts and high-resolution font cache slots.

        Args:
            font: Optional pre-built bitmap body font (ignored if height > 12px).
            font_bold: Optional pre-built bitmap bold font (ignored if height > 12px).
            font_title: Optional pre-built bitmap title font (ignored if height > 12px).
        """
        pygame.font.init()

        # Fallback native 320x180 pixel fonts (reject oversized fonts meant for 640x360+)
        self.font: pygame.font.Font = (
            font if (font and font.get_height() <= 12) else pygame.font.Font(None, 9)
        )
        self.font_bold: pygame.font.Font = (
            font_bold if (font_bold and font_bold.get_height() <= 12) else pygame.font.Font(None, 9)
        )
        self.font_title: pygame.font.Font = (
            font_title
            if (font_title and font_title.get_height() <= 12)
            else pygame.font.Font(None, 10)
        )
        self.font_tab: pygame.font.Font = pygame.font.Font(None, 9)

        # Cached high-res SysFont suite keyed by integer scale bucket (`round(scale * 10)`)
        self.last_scale: float = 1.0
        self.cached_font_scale: int = -1
        self.hr_font: Optional[pygame.font.Font] = None
        self.hr_font_bold: Optional[pygame.font.Font] = None
        self.hr_font_title: Optional[pygame.font.Font] = None
        self.hr_font_tab: Optional[pygame.font.Font] = None

    # ======================================================================
    # Font Cache & Coordinate Projection Helpers
    # ======================================================================

    @property
    def click_scale(self) -> float:
        """float: Multiplier converting virtual X offsets into active wrapping font pixels."""
        return self.last_scale if self.hr_font is not None else 1.0

    def ensure_high_res_fonts(self, scale: float) -> bool:
        """Lazily builds and caches scaled `SysFont` instances for the active display scale.

        Args:
            scale: Upscale ratio mapping 320x180 virtual pixels to native screen pixels.

        Returns:
            `True` if the scale or font bucket changed and wrapped line caches should be
            marked dirty, `False` otherwise.
        """
        dirty = False
        # Bucket by tenths of scale so minor window resize jitter does not thrash SysFont creation.
        bucket = max(1, int(round(scale * 10)))
        if abs(self.last_scale - scale) > 1e-6:
            self.last_scale = scale
            dirty = True

        if bucket == self.cached_font_scale and self.hr_font is not None:
            return dirty

        self.cached_font_scale = bucket
        self.last_scale = scale

        body_sz = max(11, int(round(3.9 * scale)))
        title_sz = max(12, int(round(4.1 * scale)))
        tab_sz = max(10, int(round(3.1 * scale)))

        self.hr_font = pygame.font.SysFont("Georgia", body_sz)
        self.hr_font_bold = pygame.font.SysFont("Segoe UI", body_sz, bold=True)
        self.hr_font_title = pygame.font.SysFont("Trebuchet MS", title_sz, bold=True)
        self.hr_font_tab = pygame.font.SysFont("Trebuchet MS", tab_sz, bold=True)
        return True

    def get_active_font_and_width(self, max_editor_width: int) -> Tuple[pygame.font.Font, int]:
        """Returns the active wrapping font and maximum line width in matching pixel space.

        Using the same font and scaled pixel width for wrapping, caret X measurement, and
        click hit-testing keeps cursor placement exact across any window resolution.

        Args:
            max_editor_width: Maximum line width in 320x180 virtual pixels.

        Returns:
            Tuple of `(active_font, max_pixel_width)`.
        """
        if self.hr_font is not None:
            return self.hr_font, max(20, int(max_editor_width * self.last_scale))
        return self.font, max_editor_width

    @staticmethod
    def fit_text(
        text: str, font: pygame.font.Font, max_width: int, ellipsis: bool = False
    ) -> str:
        """Trims `text` character-by-character so its rendered width fits within `max_width`.

        Args:
            text: Source string to measure and truncate if needed.
            font: `pygame.font.Font` used to measure pixel width.
            max_width: Maximum allowed horizontal width in pixels.
            ellipsis: Whether to append `".."` when truncation occurs.

        Returns:
            Original or truncated string guaranteed to fit inside `max_width` (or 1 char).
        """
        if font.size(text)[0] <= max_width:
            return text
        trimmed = text
        suffix = ".." if ellipsis else ""
        while len(trimmed) > 1 and font.size(trimmed + suffix)[0] > max_width:
            trimmed = trimmed[:-1]
        return trimmed + suffix

    @staticmethod
    def project_rect(
        rect: pygame.Rect, scale: float, offset: Tuple[int, int]
    ) -> pygame.Rect:
        """Projects a 320x180 virtual rectangle into native screen surface coordinates.

        Args:
            rect: Rectangle defined in 320x180 virtual coordinates.
            scale: Viewport scale multiplier.
            offset: Top-left `(ox, oy)` screen origin of the projected CRT viewport.

        Returns:
            Projected `pygame.Rect` in native window pixel coordinates.
        """
        ox, oy = offset
        return pygame.Rect(
            ox + int(rect.x * scale),
            oy + int(rect.y * scale),
            int(rect.width * scale),
            int(rect.height * scale),
        )

    # ======================================================================
    # Button Primitives
    # ======================================================================

    def _draw_button_high_res(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        text: str,
        is_hover: bool,
        scale: float,
        bg_normal: Tuple[int, int, int] = (46, 125, 50),
        bg_hover: Tuple[int, int, int] = (56, 142, 60),
        border_color: Tuple[int, int, int] = (20, 60, 25),
    ) -> None:
        """Draws a rounded pill button with anti-aliased centered text in screen space."""
        assert self.hr_font_tab is not None
        bg = bg_hover if is_hover else bg_normal
        radius = max(3, int(1.2 * scale))
        border_w = max(1, int(0.45 * scale))

        pygame.draw.rect(surface, bg, rect, border_radius=radius)
        pygame.draw.rect(surface, border_color, rect, width=border_w, border_radius=radius)

        label = self.hr_font_tab.render(text, True, (255, 255, 255))
        lx = rect.x + (rect.width - label.get_width()) // 2
        ly = rect.y + (rect.height - label.get_height()) // 2
        surface.blit(label, (lx, ly))

    def _draw_button_fallback(
        self,
        surface: pygame.Surface,
        rect: pygame.Rect,
        text: str,
        is_hover: bool,
        bg_normal: Tuple[int, int, int] = (46, 125, 50),
        bg_hover: Tuple[int, int, int] = (56, 142, 60),
        border_color: Tuple[int, int, int] = (20, 60, 25),
    ) -> None:
        """Draws a 320x180 virtual-space pill button with crisp bitmap text."""
        bg = bg_hover if is_hover else bg_normal
        pygame.draw.rect(surface, bg, rect, border_radius=2)
        pygame.draw.rect(surface, border_color, rect, width=1, border_radius=2)

        label = self.font_tab.render(text, False, (255, 255, 255))
        lx = rect.x + (rect.width - label.get_width()) // 2
        ly = rect.y + (rect.height - label.get_height()) // 2 + 1
        surface.blit(label, (lx, ly))

    # ======================================================================
    # Pass 2: High-Resolution Native Overlay Rendering
    # ======================================================================

    def render_high_res(
        self,
        view: EditorView,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
    ) -> None:
        """Pass 2: Draws 1:1 native-resolution editor text, chips, and controls onto `surface`.

        Args:
            view: Owning `EditorView` providing layout rects, buffer, and contract state.
            surface: Native-resolution display `pygame.Surface`.
            virtual_mouse_pos: Cursor `(mx, my)` in 320x180 virtual coordinates.
            scale: Viewport scale factor from 320x180 to screen space.
            offset: Top-left `(ox, oy)` screen origin of the CRT canvas.
        """
        if self.ensure_high_res_fonts(scale):
            view.buffer.mark_dirty()

        assert self.hr_font is not None
        assert self.hr_font_bold is not None
        assert self.hr_font_title is not None
        assert self.hr_font_tab is not None

        ox, oy = offset
        mx, my = virtual_mouse_pos
        ms_start = view._get_ms_start()
        current_words = view.buffer.get_word_count()
        radius = max(3, int(1.2 * scale))
        border_w = max(1, int(0.45 * scale))

        # ------------------------------------------------------------------
        # 1. Right Control Column: Work Mode Header & Slot Chips
        # ------------------------------------------------------------------
        col_sx = ox + int(view.col_x * scale)
        col_sw = int(view.col_w * scale)
        hdr_surf = self.hr_font_tab.render("WORK MODE", True, (50, 65, 60))
        hx = col_sx + (col_sw - hdr_surf.get_width()) // 2
        surface.blit(hdr_surf, (hx, oy + int(44.5 * scale)))

        # Free-Writing Chip (y=51..59)
        free_s = self.project_rect(view.free_chip_rect, scale, offset)
        is_free_active = view.active_contract is None
        free_bg = (46, 125, 50) if is_free_active else (210, 220, 215)
        free_fg = (255, 255, 255) if is_free_active else (40, 55, 50)
        pygame.draw.rect(surface, free_bg, free_s, border_radius=radius)
        pygame.draw.rect(surface, (20, 60, 25), free_s, width=border_w, border_radius=radius)
        free_txt = self.hr_font_tab.render("[ FREE ]", True, free_fg)
        fx = free_s.x + (free_s.width - free_txt.get_width()) // 2
        fy = free_s.y + (free_s.height - free_txt.get_height()) // 2
        surface.blit(free_txt, (fx, fy))

        # Dedicated NPC Special Commission Chip (y=60..68, gold/amber styling)
        if view.special_contract is not None:
            sp_s = self.project_rect(view.special_chip_rect, scale, offset)
            is_sp_active = view.special_slot_selected
            sp_bg = (196, 132, 24) if is_sp_active else (242, 224, 178)
            sp_fg = (255, 255, 255) if is_sp_active else (92, 58, 12)
            sp_border = (110, 68, 8) if is_sp_active else (155, 110, 32)
            pygame.draw.rect(surface, sp_bg, sp_s, border_radius=radius)
            pygame.draw.rect(surface, sp_border, sp_s, width=border_w, border_radius=radius)

            client_name = str(
                view.special_contract.get("npc_name")
                or view.special_contract.get("publisher")
                or "Special"
            )
            sp_display = self.fit_text(
                f"*{client_name}",
                self.hr_font_tab,
                max(12, sp_s.width - int(3 * scale)),
            )
            sp_txt = self.hr_font_tab.render(sp_display, True, sp_fg)
            spx = sp_s.x + (sp_s.width - sp_txt.get_width()) // 2
            spy = sp_s.y + (sp_s.height - sp_txt.get_height()) // 2
            surface.blit(sp_txt, (spx, spy))

        # Standard Publisher Contract Chips (slots 0..2, y=69..95)
        for i, c_item in enumerate(view.active_contracts):
            chip_s = self.project_rect(view._get_contract_chip_rect(i), scale, offset)
            is_c_active = view.active_contract_index == i
            c_bg = (46, 125, 50) if is_c_active else (210, 220, 215)
            c_fg = (255, 255, 255) if is_c_active else (40, 55, 50)
            pygame.draw.rect(surface, c_bg, chip_s, border_radius=radius)
            pygame.draw.rect(surface, (20, 60, 25), chip_s, width=border_w, border_radius=radius)

            pub_name = str(c_item.get("publisher", f"Job {i + 1}"))
            display_str = self.fit_text(
                f"{i + 1}.{pub_name}",
                self.hr_font_tab,
                max(12, chip_s.width - int(3 * scale)),
            )
            c_txt = self.hr_font_tab.render(display_str, True, c_fg)
            cx = chip_s.x + (chip_s.width - c_txt.get_width()) // 2
            cy = chip_s.y + (chip_s.height - c_txt.get_height()) // 2
            surface.blit(c_txt, (cx, cy))

        div_y = oy + int(96 * scale)
        pygame.draw.line(
            surface,
            (180, 195, 185),
            (col_sx, div_y),
            (col_sx + col_sw - 1, div_y),
            width=max(1, int(0.35 * scale)),
        )

        # ------------------------------------------------------------------
        # 2. Top Header Row (Row 0: y=44) & Contract Prompt Lines
        # ------------------------------------------------------------------
        sx = ox + int(view.start_x * scale)
        right_anchor_x = ox + int((view.start_x + view.max_editor_width) * scale)
        row_h = view.line_height * scale

        def _row_y(row_idx: int, font_obj: pygame.font.Font) -> int:
            top = oy + int((view.base_y + row_idx * view.line_height) * scale)
            # Ruled line sits in the bottom 1 virtual px of each 6px row;
            # align font baseline flush with its top edge (row_h - 1.0 * scale).
            pad = max(0, int(row_h - font_obj.get_ascent() - (1.0 * scale)))
            return top + pad

        contract = view.active_contract
        if contract:
            is_special = bool(contract.get("is_special_job"))
            pub = str(contract.get("publisher", "Pulp"))
            genre = str(contract.get("genre", "Article")).split("/")[0].strip()
            w_target = contract.get("words", contract.get("min_words", 300))
            pay = contract.get("pay", 50)
            topic = str(contract.get("topic", contract.get("title", "General Prompt")))

            wc_color = (20, 125, 45) if current_words >= w_target else (90, 100, 110)
            wc_str = f"{current_words}/{w_target}w"
            wc_surf = self.hr_font_bold.render(wc_str, True, wc_color)
            wc_x = right_anchor_x - wc_surf.get_width()
            surface.blit(wc_surf, (wc_x, _row_y(0, self.hr_font_bold)))

            max_header_w = max(20, wc_x - sx - int(4 * scale))
            if is_special:
                npc_label = str(contract.get("npc_name") or pub)
                raw_header = f"[SPECIAL] {npc_label} | ${pay}"
                header_color = (140, 82, 10)
            else:
                raw_header = f"{pub} | {genre} | ${pay}"
                header_color = (20, 60, 25)

            header_str = self.fit_text(
                raw_header,
                self.hr_font_title,
                max_header_w,
                ellipsis=True,
            )
            header_surf = self.hr_font_title.render(header_str, True, header_color)
            surface.blit(header_surf, (sx, _row_y(0, self.hr_font_title)))

            prompt_str = f"Prompt: {topic}"
            active_font, active_max_w = self.get_active_font_and_width(view.max_editor_width)
            prompt_lines = wrap_text_with_indices(prompt_str, active_font, active_max_w)
            max_prompt_rows = max(1, ms_start - 1)
            for i, p_line in enumerate(prompt_lines[:max_prompt_rows]):
                prompt_surf = self.hr_font.render(p_line["text"], True, (65, 80, 90))
                surface.blit(prompt_surf, (sx, _row_y(i + 1, self.hr_font)))
        else:
            mode_surf = self.hr_font_title.render("Mode: Free Writing", True, (20, 60, 25))
            surface.blit(mode_surf, (sx, _row_y(0, self.hr_font_title)))

            wc_str = f"Words: {current_words}"
            wc_surf = self.hr_font_bold.render(wc_str, True, (65, 80, 90))
            wc_x = right_anchor_x - wc_surf.get_width()
            surface.blit(wc_surf, (wc_x, _row_y(0, self.hr_font_bold)))

        # ------------------------------------------------------------------
        # 3. Manuscript Body Rows & Blinking Caret
        # ------------------------------------------------------------------
        active_font, active_max_w = self.get_active_font_and_width(view.max_editor_width)
        lines = view.buffer.get_wrapped_lines(active_font, active_max_w)
        max_visible_lines = view._get_max_visible_lines(ms_start)
        total_lines = len(lines)
        max_scroll = max(0, total_lines - max_visible_lines)
        view.buffer.scroll_offset = max(0, min(view.buffer.scroll_offset, max_scroll))

        visible_lines = lines[
            view.buffer.scroll_offset : view.buffer.scroll_offset + max_visible_lines
        ]
        for idx, line_data in enumerate(visible_lines):
            current_line_idx = ms_start + idx
            txt_surf = self.hr_font.render(line_data["text"], True, (25, 25, 25))
            surface.blit(txt_surf, (sx, _row_y(current_line_idx, self.hr_font)))

        cursor_line_idx, _, cursor_x_offset = view.buffer.get_cursor_line_and_x(
            active_font, lines
        )
        if view.buffer.scroll_offset <= cursor_line_idx < view.buffer.scroll_offset + max_visible_lines:
            # 400 ms half-period blink cadence
            if (pygame.time.get_ticks() // 400) % 2 == 0:
                visible_screen_line = ms_start + (cursor_line_idx - view.buffer.scroll_offset)
                caret_w = max(2, int(0.5 * scale))
                caret_h = max(8, min(int(row_h * 0.85), self.hr_font.get_height()))
                cursor_blit_x = sx + cursor_x_offset
                cursor_blit_y = _row_y(visible_screen_line, self.hr_font)
                pygame.draw.rect(
                    surface, (20, 60, 25), (cursor_blit_x, cursor_blit_y, caret_w, caret_h)
                )

        # ------------------------------------------------------------------
        # 4. Proportional Paper Scrollbar
        # ------------------------------------------------------------------
        if total_lines > max_visible_lines:
            track_x = ox + int(view.scrollbar_x * scale)
            track_y = oy + int((view.base_y + ms_start * view.line_height) * scale)
            track_h = int(max_visible_lines * row_h)
            track_w = max(4, int(2.5 * scale))
            sb_radius = max(2, track_w // 2)

            pygame.draw.rect(
                surface,
                (225, 215, 205),
                (track_x, track_y, track_w, track_h),
                border_radius=sb_radius,
            )
            thumb_h = max(12, int(track_h * (max_visible_lines / total_lines)))
            scroll_pct = view.buffer.scroll_offset / max_scroll if max_scroll > 0 else 0
            thumb_y = track_y + int((track_h - thumb_h) * scroll_pct)
            pygame.draw.rect(
                surface,
                (110, 130, 120),
                (track_x, thumb_y, track_w, thumb_h),
                border_radius=sb_radius,
            )

        # ------------------------------------------------------------------
        # 5. Action Buttons (NEW, LOAD, SAVE, SUBMIT, ABANDON) & F12 Badge
        # ------------------------------------------------------------------
        self._draw_button_high_res(
            surface,
            self.project_rect(view.new_btn_rect, scale, offset),
            "NEW",
            view.new_btn_rect.collidepoint(mx, my),
            scale,
            bg_normal=(42, 108, 128),
            bg_hover=(52, 132, 156),
            border_color=(20, 52, 64),
        )
        self._draw_button_high_res(
            surface,
            self.project_rect(view.load_btn_rect, scale, offset),
            "LOAD",
            view.load_btn_rect.collidepoint(mx, my),
            scale,
        )
        self._draw_button_high_res(
            surface,
            self.project_rect(view.save_btn_rect, scale, offset),
            "SAVE",
            view.save_btn_rect.collidepoint(mx, my),
            scale,
        )

        if contract:
            self._draw_button_high_res(
                surface,
                self.project_rect(view.submit_btn_rect, scale, offset),
                "SUBMIT",
                view.submit_btn_rect.collidepoint(mx, my),
                scale,
            )
            self._draw_button_high_res(
                surface,
                self.project_rect(view.abandon_btn_rect, scale, offset),
                "ABANDON",
                view.abandon_btn_rect.collidepoint(mx, my),
                scale,
                bg_normal=(140, 40, 40),
                bg_hover=(180, 50, 50),
                border_color=(255, 100, 100),
            )

        if view.debug_copy_paste_enabled:
            dbg_s = self.project_rect(view.debug_badge_rect, scale, offset)
            pygame.draw.rect(surface, (180, 90, 0), dbg_s, border_radius=radius)
            pygame.draw.rect(surface, (255, 140, 0), dbg_s, width=border_w, border_radius=radius)
            dbg_txt = self.hr_font_tab.render("PASTE ON", True, (255, 255, 255))
            dx = dbg_s.x + (dbg_s.width - dbg_txt.get_width()) // 2
            dy = dbg_s.y + (dbg_s.height - dbg_txt.get_height()) // 2
            surface.blit(dbg_txt, (dx, dy))

    # ======================================================================
    # Pass 1: Fallback 320x180 Virtual Surface Rendering
    # ======================================================================

    def render_fallback(
        self,
        view: EditorView,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        """Pass 1: Draws fallback 320x180 bitmap editor UI onto `surface`.

        Args:
            view: Owning `EditorView` providing layout rects, buffer, and contract state.
            surface: 320x180 virtual `pygame.Surface`.
            virtual_mouse_pos: Cursor `(mx, my)` in 320x180 virtual coordinates.
        """
        mx, my = virtual_mouse_pos
        ms_start = view._get_ms_start()
        current_words = view.buffer.get_word_count()

        # 1. Right Control Column
        hdr_surf = self.font_tab.render("WORK MODE", False, (50, 65, 60))
        hx = view.col_x + (view.col_w - hdr_surf.get_width()) // 2
        surface.blit(hdr_surf, (hx, 45))

        # Free-Writing Chip (y=51..59)
        is_free_active = view.active_contract is None
        free_bg = (46, 125, 50) if is_free_active else (210, 220, 215)
        free_fg = (255, 255, 255) if is_free_active else (40, 55, 50)
        pygame.draw.rect(surface, free_bg, view.free_chip_rect, border_radius=2)
        pygame.draw.rect(surface, (20, 60, 25), view.free_chip_rect, width=1, border_radius=2)
        free_txt = self.font_tab.render("[ FREE ]", False, free_fg)
        fx = view.free_chip_rect.x + (view.free_chip_rect.width - free_txt.get_width()) // 2
        fy = view.free_chip_rect.y + (view.free_chip_rect.height - free_txt.get_height()) // 2 + 1
        surface.blit(free_txt, (fx, fy))

        # Dedicated NPC Special Commission Chip (y=60..68, gold/amber styling)
        if view.special_contract is not None:
            is_sp_active = view.special_slot_selected
            sp_bg = (196, 132, 24) if is_sp_active else (242, 224, 178)
            sp_fg = (255, 255, 255) if is_sp_active else (92, 58, 12)
            sp_border = (110, 68, 8) if is_sp_active else (155, 110, 32)
            pygame.draw.rect(surface, sp_bg, view.special_chip_rect, border_radius=2)
            pygame.draw.rect(surface, sp_border, view.special_chip_rect, width=1, border_radius=2)

            client_name = str(
                view.special_contract.get("npc_name")
                or view.special_contract.get("publisher")
                or "Special"
            )
            sp_display = self.fit_text(f"*{client_name}", self.font_tab, view.col_w - 4)
            sp_txt = self.font_tab.render(sp_display, False, sp_fg)
            spx = view.special_chip_rect.x + (view.special_chip_rect.width - sp_txt.get_width()) // 2
            spy = (
                view.special_chip_rect.y
                + (view.special_chip_rect.height - sp_txt.get_height()) // 2
                + 1
            )
            surface.blit(sp_txt, (spx, spy))

        # Standard Publisher Contract Chips (slots 0..2, y=69..95)
        for i, c_item in enumerate(view.active_contracts):
            chip_rect = view._get_contract_chip_rect(i)
            is_c_active = view.active_contract_index == i
            c_bg = (46, 125, 50) if is_c_active else (210, 220, 215)
            c_fg = (255, 255, 255) if is_c_active else (40, 55, 50)
            pygame.draw.rect(surface, c_bg, chip_rect, border_radius=2)
            pygame.draw.rect(surface, (20, 60, 25), chip_rect, width=1, border_radius=2)

            pub_name = str(c_item.get("publisher", f"Job {i + 1}"))
            display_str = self.fit_text(f"{i + 1}.{pub_name}", self.font_tab, view.col_w - 4)
            c_txt = self.font_tab.render(display_str, False, c_fg)
            cx = chip_rect.x + (chip_rect.width - c_txt.get_width()) // 2
            cy = chip_rect.y + (chip_rect.height - c_txt.get_height()) // 2 + 1
            surface.blit(c_txt, (cx, cy))

        pygame.draw.line(
            surface,
            (180, 195, 185),
            (view.col_x, 96),
            (view.col_x + view.col_w - 1, 96),
        )

        # 2. Header Row & Contract Prompt Lines
        right_anchor_x = view.start_x + view.max_editor_width
        contract = view.active_contract

        if contract:
            is_special = bool(contract.get("is_special_job"))
            pub = str(contract.get("publisher", "Pulp"))
            genre = str(contract.get("genre", "Article")).split("/")[0].strip()
            w_target = contract.get("words", contract.get("min_words", 300))
            pay = contract.get("pay", 50)
            topic = str(contract.get("topic", contract.get("title", "General Prompt")))

            wc_color = (20, 125, 45) if current_words >= w_target else (90, 100, 110)
            wc_str = f"{current_words}/{w_target}w"
            wc_surf = self.font_bold.render(wc_str, False, wc_color)
            wc_x = right_anchor_x - wc_surf.get_width()
            surface.blit(wc_surf, (wc_x, view.base_y - 1))

            max_header_w = max(20, wc_x - view.start_x - 4)
            if is_special:
                npc_label = str(contract.get("npc_name") or pub)
                raw_header = f"[SPECIAL] {npc_label} | ${pay}"
                header_color = (140, 82, 10)
            else:
                raw_header = f"{pub} | {genre} | ${pay}"
                header_color = (20, 60, 25)

            header_str = self.fit_text(
                raw_header,
                self.font_title,
                max_header_w,
                ellipsis=True,
            )
            header_surf = self.font_title.render(header_str, False, header_color)
            surface.blit(header_surf, (view.start_x, view.base_y - 1))

            prompt_str = f"Prompt: {topic}"
            prompt_lines = wrap_text_with_indices(
                prompt_str, self.font, view.max_editor_width
            )
            max_prompt_rows = max(1, ms_start - 1)
            for i, p_line in enumerate(prompt_lines[:max_prompt_rows]):
                prompt_surf = self.font.render(p_line["text"], False, (65, 80, 90))
                surface.blit(
                    prompt_surf,
                    (view.start_x, view.base_y + ((i + 1) * view.line_height) - 1),
                )
        else:
            mode_surf = self.font_title.render("Mode: Free Writing", False, (20, 60, 25))
            surface.blit(mode_surf, (view.start_x, view.base_y - 1))

            wc_str = f"Words: {current_words}"
            wc_surf = self.font_bold.render(wc_str, False, (65, 80, 90))
            wc_x = right_anchor_x - wc_surf.get_width()
            surface.blit(wc_surf, (wc_x, view.base_y - 1))

        # 3. Manuscript Body Rows & Blinking Caret
        active_font, active_max_w = self.get_active_font_and_width(view.max_editor_width)
        lines = view.buffer.get_wrapped_lines(active_font, active_max_w)
        max_visible_lines = view._get_max_visible_lines(ms_start)
        total_lines = len(lines)
        max_scroll = max(0, total_lines - max_visible_lines)
        view.buffer.scroll_offset = max(0, min(view.buffer.scroll_offset, max_scroll))

        visible_lines = lines[
            view.buffer.scroll_offset : view.buffer.scroll_offset + max_visible_lines
        ]
        for idx, line_data in enumerate(visible_lines):
            current_line_idx = ms_start + idx
            blit_y = view.base_y + (current_line_idx * view.line_height) - 1
            txt_surf = self.font.render(line_data["text"], False, (25, 25, 25))
            surface.blit(txt_surf, (view.start_x, blit_y))

        cursor_line_idx, _, cursor_x_offset = view.buffer.get_cursor_line_and_x(
            active_font, lines
        )
        if view.buffer.scroll_offset <= cursor_line_idx < view.buffer.scroll_offset + max_visible_lines:
            if (pygame.time.get_ticks() // 400) % 2 == 0:
                visible_screen_line = ms_start + (cursor_line_idx - view.buffer.scroll_offset)
                cursor_blit_x = view.start_x + cursor_x_offset
                cursor_blit_y = view.base_y + (visible_screen_line * view.line_height)
                pygame.draw.rect(surface, (20, 60, 25), (cursor_blit_x, cursor_blit_y, 1, 5))

        # 4. Proportional Paper Scrollbar
        if total_lines > max_visible_lines:
            track_y = view.base_y + (ms_start * view.line_height)
            track_h = max_visible_lines * view.line_height
            track_w = 3

            pygame.draw.rect(
                surface,
                (225, 215, 205),
                (view.scrollbar_x, track_y, track_w, track_h),
                border_radius=1,
            )
            thumb_h = max(6, int(track_h * (max_visible_lines / total_lines)))
            scroll_pct = view.buffer.scroll_offset / max_scroll if max_scroll > 0 else 0
            thumb_y = track_y + int((track_h - thumb_h) * scroll_pct)
            pygame.draw.rect(
                surface,
                (110, 130, 120),
                (view.scrollbar_x, thumb_y, track_w, thumb_h),
                border_radius=1,
            )

        # 5. Action Buttons (NEW, LOAD, SAVE, SUBMIT, ABANDON) & F12 Badge
        self._draw_button_fallback(
            surface,
            view.new_btn_rect,
            "NEW",
            view.new_btn_rect.collidepoint(mx, my),
            bg_normal=(42, 108, 128),
            bg_hover=(52, 132, 156),
            border_color=(20, 52, 64),
        )
        self._draw_button_fallback(
            surface, view.load_btn_rect, "LOAD", view.load_btn_rect.collidepoint(mx, my)
        )
        self._draw_button_fallback(
            surface, view.save_btn_rect, "SAVE", view.save_btn_rect.collidepoint(mx, my)
        )

        if contract:
            self._draw_button_fallback(
                surface,
                view.submit_btn_rect,
                "SUBMIT",
                view.submit_btn_rect.collidepoint(mx, my),
            )
            self._draw_button_fallback(
                surface,
                view.abandon_btn_rect,
                "ABANDON",
                view.abandon_btn_rect.collidepoint(mx, my),
                bg_normal=(140, 40, 40),
                bg_hover=(180, 50, 50),
                border_color=(255, 100, 100),
            )

        if view.debug_copy_paste_enabled:
            pygame.draw.rect(surface, (180, 90, 0), view.debug_badge_rect, border_radius=2)
            pygame.draw.rect(
                surface, (255, 140, 0), view.debug_badge_rect, width=1, border_radius=2
            )
            dbg_txt = self.font_tab.render("PASTE ON", False, (255, 255, 255))
            dx = view.debug_badge_rect.x + (view.debug_badge_rect.width - dbg_txt.get_width()) // 2
            dy = (
                view.debug_badge_rect.y
                + (view.debug_badge_rect.height - dbg_txt.get_height()) // 2
                + 1
            )
            surface.blit(dbg_txt, (dx, dy))