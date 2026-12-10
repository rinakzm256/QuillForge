"""Modal overlay for browsing, searching, tagging, loading, and deleting .txt manuscripts."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import pygame

from ui_core.base_modal import MODAL_THEME_SLATE, BaseModal
from ui_core.button import (
    BTN_CLOSE,
    BTN_DANGER,
    BTN_DISABLED,
    BTN_NEUTRAL,
    BTN_PRIMARY,
    PillButton,
)
from ui_core.font_cache import fit_text, get_font_cache
from ui_core.frame_context import ColorRGB, FrameContext
from ui_core.scroll_list import ScrollList
from ui_core.text_input import TextInputField

__all__ = ["FileBrowserModal"]


class FileBrowserModal(BaseModal):
    """Modal overlay allowing the user to search, tag, load, or delete .txt manuscripts."""

    def __init__(
        self, event_bus: Any, file_io_manager: Any, is_portfolio: bool = False
    ) -> None:
        self.file_io_manager = file_io_manager
        self.is_portfolio = is_portfolio

        self.search_query: str = ""
        self.active_tag_filter: Optional[str] = None
        self.tag_chip_rects: List[Tuple[str, pygame.Rect]] = []
        self.is_editing_tags: bool = False

        self.entries: List[Dict[str, Any]] = []
        self.file_list: List[str] = []
        self.selected_index: Optional[int] = None
        self._last_click_idx: Optional[int] = None
        self._last_click_ticks: int = 0

        # Centered within 320x180 CRT glass (x: 28..292, y: 24..156)
        box_rect = pygame.Rect(34, 24, 252, 132)
        title_text = (
            "PORTFOLIO ARCHIVE" if self.is_portfolio else "IN-PROGRESS MANUSCRIPTS"
        )

        super().__init__(
            event_bus=event_bus,
            box_rect=box_rect,
            title=title_text,
            dismiss_event="FILE_BROWSER_DISMISSED",
            theme=MODAL_THEME_SLATE,
            divider_offset_y=18.0,
            close_on_escape=False,  # Handled in _on_event so Esc clears search/tag edit first
        )

        self.close_btn = pygame.Rect(
            self.box_rect.right - 18, self.box_rect.y + 4, 13, 13
        )

        # Search bar + clear [X] button
        self.search_rect = pygame.Rect(
            self.box_rect.x + 8,
            self.box_rect.y + 21,
            self.box_rect.width - 30,
            13,
        )
        self.clear_search_rect = pygame.Rect(
            self.search_rect.right + 2,
            self.search_rect.y,
            12,
            13,
        )
        self.search_input = TextInputField(
            rect=self.search_rect,
            initial_value="",
            max_length=28,
            on_change=self._on_search_change,
            on_submit=lambda _: self._load_selected(),
        )

        # Tag filter strip (y = box.y + 36, h = 11)
        self.tag_strip_y = self.box_rect.y + 36

        # Manuscript ScrollList (y = box.y + 49, h = 46 -> 3 rows x 14px)
        self.list_rect = pygame.Rect(
            self.box_rect.x + 8,
            self.box_rect.y + 49,
            self.box_rect.width - 18,
            46,
        )
        track_rect = pygame.Rect(
            self.box_rect.right - 7,
            self.list_rect.y,
            3,
            self.list_rect.height,
        )

        self.item_height: int = 14
        self.scroll_list = ScrollList(
            rect=self.list_rect,
            item_height=self.item_height,
            track_rect=track_rect,
            row_gap=2,
        )

        # Selected file metadata + inline tag editor bar (y = box.y + 97, h = 13)
        self.meta_bar_rect = pygame.Rect(
            self.box_rect.x + 8,
            self.box_rect.y + 97,
            self.box_rect.width - 54,
            13,
        )
        self.edit_tags_btn_rect = pygame.Rect(
            self.meta_bar_rect.right + 2,
            self.box_rect.y + 97,
            36,
            13,
        )
        self.tag_edit_input = TextInputField(
            rect=self.meta_bar_rect,
            initial_value="",
            max_length=48,
            on_change=lambda _: None,
            on_submit=lambda _: self._commit_tag_edit(),
        )

        # Footer Buttons: [ LOAD ] ([ DELETE ]) [ CANCEL ]
        footer_y = self.box_rect.bottom - 18
        footer_h = 14

        self.load_btn = pygame.Rect(self.box_rect.x + 8, footer_y, 48, footer_h)
        self.delete_btn = pygame.Rect(self.box_rect.x + 60, footer_y, 52, footer_h)
        self.cancel_btn = pygame.Rect(self.box_rect.right - 54, footer_y, 46, footer_h)

        self.close_button = PillButton(
            rect=self.close_btn,
            label="X",
            on_click=self.dismiss,
            style=BTN_CLOSE,
        )
        self.load_button = PillButton(
            rect=self.load_btn,
            label="LOAD",
            on_click=self._load_selected,
            style=BTN_DISABLED,
        )
        self.delete_button = PillButton(
            rect=self.delete_btn,
            label="DELETE",
            on_click=self._request_delete_selected,
            style=BTN_DISABLED,
        )
        self.cancel_button = PillButton(
            rect=self.cancel_btn,
            label="CANCEL",
            on_click=self.dismiss,
            style=BTN_NEUTRAL,
        )

        if self.is_portfolio:
            self.buttons = [
                self.close_button,
                self.load_button,
                self.cancel_button,
            ]
        else:
            self.buttons = [
                self.close_button,
                self.load_button,
                self.delete_button,
                self.cancel_button,
            ]

        self.refresh_files()

    @property
    def scroll_offset(self) -> int:
        """Current vertical scroll offset in 320x180 virtual pixels."""
        return self.scroll_list.scroll_offset

    @scroll_offset.setter
    def scroll_offset(self, value: int) -> None:
        self.scroll_list.scroll_offset = value

    @property
    def selected_entry(self) -> Optional[Dict[str, Any]]:
        """Metadata dict for the currently selected manuscript."""
        if (
            self.selected_index is not None
            and 0 <= self.selected_index < len(self.entries)
        ):
            return self.entries[self.selected_index]
        return None

    @property
    def selected_filename(self) -> Optional[str]:
        """Currently selected ``.txt`` filename, or ``None`` if list is empty."""
        entry = self.selected_entry
        return str(entry["filename"]) if entry else None

    def _on_search_change(self, new_query: str) -> None:
        self.search_query = new_query
        self.refresh_files()

    def _toggle_tag_filter(self, tag: str) -> None:
        self.active_tag_filter = None if self.active_tag_filter == tag else tag
        self.refresh_files()

    def _start_tag_edit(self) -> None:
        entry = self.selected_entry
        if entry is None:
            return
        self.is_editing_tags = True
        self.tag_edit_input.value = ", ".join(entry.get("tags", []))

    def _commit_tag_edit(self) -> None:
        entry = self.selected_entry
        if entry is not None and hasattr(self.file_io_manager, "set_file_tags"):
            raw_tags = [t.strip() for t in self.tag_edit_input.value.split(",")]
            self.file_io_manager.set_file_tags(
                entry["filename"], raw_tags, is_portfolio=self.is_portfolio
            )
        self.is_editing_tags = False
        self.refresh_files()

    def _sync_button_styles(self) -> None:
        """Enables or disables footer action buttons based on whether a row is selected."""
        has_selection = self.selected_filename is not None
        self.load_button.style = BTN_PRIMARY if has_selection else BTN_DISABLED
        self.delete_button.style = BTN_DANGER if has_selection else BTN_DISABLED

    def _ensure_selected_visible(self) -> None:
        """Scrolls the viewport if ``selected_index`` moves outside visible bounds."""
        if self.selected_index is None:
            return
        row_top = self.selected_index * self.item_height
        row_bottom = row_top + self.item_height
        if row_top < self.scroll_list.scroll_offset:
            self.scroll_list.scroll_offset = row_top
        elif row_bottom > self.scroll_list.scroll_offset + self.list_rect.height:
            self.scroll_list.scroll_offset = row_bottom - self.list_rect.height

    def refresh_files(self) -> None:
        """Reloads filtered manuscript entries from disk and clamps selection."""
        if hasattr(self.file_io_manager, "get_file_entries"):
            self.entries = self.file_io_manager.get_file_entries(
                is_portfolio=self.is_portfolio,
                search_query=self.search_query,
                tag_filter=self.active_tag_filter,
            )
        else:
            raw_files = self.file_io_manager.get_file_list(
                is_portfolio=self.is_portfolio
            )
            self.entries = [
                {
                    "filename": f,
                    "stem": f.replace(".txt", ""),
                    "tags": [],
                    "word_count": 0,
                    "contract": None,
                    "preview": "",
                }
                for f in raw_files
            ]

        self.file_list = [str(e["filename"]) for e in self.entries]

        if not self.entries:
            self.selected_index = None
            self.scroll_list.scroll_offset = 0
            self.is_editing_tags = False
        else:
            if self.selected_index is None:
                self.selected_index = 0
            else:
                self.selected_index = min(
                    self.selected_index, len(self.entries) - 1
                )
            self._ensure_selected_visible()
        self._sync_button_styles()

    def _load_selected(self) -> None:
        """Reads the selected manuscript from disk, emits ``LOAD_LOCAL_FILE``, and closes."""
        filename = self.selected_filename
        if not filename:
            return
        content, contract = self.file_io_manager.read_file(
            filename, self.is_portfolio
        )
        self.emit(
            "LOAD_LOCAL_FILE",
            filename=filename,
            content=content,
            contract=contract,
        )
        self.dismiss()

    def _request_delete_selected(self) -> None:
        """Emits ``REQUEST_DELETE_DRAFT`` to open the confirmation modal for the selected draft."""
        if self.is_portfolio:
            return
        filename = self.selected_filename
        if not filename:
            return
        self.emit("REQUEST_DELETE_DRAFT", filename=filename)

    def _on_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        """Handles search typing, tag chip filtering, inline tag editing, and row selection."""
        mx, my = virtual_mouse_pos

        # 1. Inline tag editing mode for the currently selected manuscript
        if self.is_editing_tags:
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                self.is_editing_tags = False
                return True
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                if self.edit_tags_btn_rect.collidepoint(mx, my):
                    self._commit_tag_edit()
                    return True
                if not self.meta_bar_rect.collidepoint(mx, my):
                    self._commit_tag_edit()
                    return True
            return self.tag_edit_input.handle_event(event)

        # 2. Mousewheel scrolling on file list
        if self.scroll_list.handle_scroll(event, len(self.entries)):
            return True

        # 3. Mouse clicks on search clear button, tag filter chips, tag editor button, or rows
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.clear_search_rect.collidepoint(mx, my):
                self.search_input.value = ""
                self.search_query = ""
                self.active_tag_filter = None
                self.refresh_files()
                return True

            for tag_name, chip_rect in self.tag_chip_rects:
                if chip_rect.collidepoint(mx, my):
                    self._toggle_tag_filter(tag_name)
                    return True

            if (
                self.selected_entry is not None
                and self.edit_tags_btn_rect.collidepoint(mx, my)
            ):
                self._start_tag_edit()
                return True

            clicked_idx = self.scroll_list.get_clicked_index(
                virtual_mouse_pos, len(self.entries)
            )
            if clicked_idx is not None:
                now = pygame.time.get_ticks()
                is_double_click = (
                    clicked_idx == self._last_click_idx
                    and (now - self._last_click_ticks) <= 350
                )
                self.selected_index = clicked_idx
                self._last_click_idx = clicked_idx
                self._last_click_ticks = now
                self._sync_button_styles()

                if is_double_click:
                    self._load_selected()
                return True

        # 4. Keyboard navigation & live search bar input
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.search_query or self.active_tag_filter:
                    self.search_input.value = ""
                    self.search_query = ""
                    self.active_tag_filter = None
                    self.refresh_files()
                else:
                    self.dismiss()
                return True

            if event.key == pygame.K_UP and self.entries:
                cur = self.selected_index if self.selected_index is not None else 0
                self.selected_index = max(0, cur - 1)
                self._ensure_selected_visible()
                self._sync_button_styles()
                return True

            if event.key == pygame.K_DOWN and self.entries:
                cur = self.selected_index if self.selected_index is not None else 0
                self.selected_index = min(len(self.entries) - 1, cur + 1)
                self._ensure_selected_visible()
                self._sync_button_styles()
                return True

        # Route typing / backspace / Enter into live search input
        if self.search_input.handle_event(event):
            return True

        return False

    def _draw_tag_filter_strip(
        self, frame: FrameContext, box_s: pygame.Rect
    ) -> None:
        """Renders clickable tag filter pills at the top of the file browser."""
        fonts = get_font_cache()
        body_font = fonts.get("body", frame)
        mx, my = frame.mouse_pos

        all_tags = (
            self.file_io_manager.get_all_tags(is_portfolio=self.is_portfolio)
            if hasattr(self.file_io_manager, "get_all_tags")
            else []
        )
        self.tag_chip_rects = []

        vx = self.box_rect.x + 8
        vy = self.tag_strip_y
        max_vx = self.box_rect.right - 8

        if not all_tags:
            hint = body_font.render(
                "Tags: (none yet - click +TAG below to organize)",
                frame.antialias,
                (130, 148, 162),
            )
            frame.target.blit(
                hint,
                (
                    box_s.x + frame.sw(8),
                    box_s.y + frame.sh(vy - self.box_rect.y),
                ),
            )
            return

        for tag in all_tags[:6]:
            label = f"#{tag}"
            chip_w = max(24, min(62, len(label) * 5 + 8))
            if vx + chip_w > max_vx:
                break
            v_rect = pygame.Rect(vx, vy, chip_w, 10)
            self.tag_chip_rects.append((tag, v_rect))

            s_rect = pygame.Rect(
                box_s.x + frame.sw(v_rect.x - self.box_rect.x),
                box_s.y + frame.sh(v_rect.y - self.box_rect.y),
                frame.sw(v_rect.width),
                frame.sh(v_rect.height),
            )
            active = self.active_tag_filter == tag
            hovered = v_rect.collidepoint(mx, my)

            bg = (
                (0, 165, 125)
                if active
                else ((52, 74, 94) if hovered else (36, 48, 62))
            )
            txt = (
                (16, 28, 24)
                if active
                else ((230, 245, 240) if hovered else (165, 195, 210))
            )
            pygame.draw.rect(
                frame.target, bg, s_rect, border_radius=frame.inner_radius
            )
            lbl_surf = body_font.render(label, frame.antialias, txt)
            frame.target.blit(
                lbl_surf,
                (
                    s_rect.centerx - lbl_surf.get_width() // 2,
                    s_rect.centery - lbl_surf.get_height() // 2,
                ),
            )
            vx += chip_w + 3

    def _draw_content(self, frame: FrameContext, box_s: pygame.Rect) -> None:
        """Renders search bar, tag chips, manuscript list, and selected file metadata."""
        self._sync_button_styles()
        fonts = get_font_cache()
        body_font = fonts.get("body", frame)
        bold_font = fonts.get("bold", frame)
        mx, my = frame.mouse_pos

        # 1. Search Input + Placeholder + [X] Clear Button
        self.search_input.draw(frame)
        if not self.search_query:
            ph_surf = body_font.render(
                "Search name, tag, or text...", frame.antialias, (115, 130, 145)
            )
            frame.target.blit(
                ph_surf,
                (
                    box_s.x + frame.sw(12),
                    box_s.y + frame.sh(23.5),
                ),
            )

        clr_s = pygame.Rect(
            box_s.x + frame.sw(self.clear_search_rect.x - self.box_rect.x),
            box_s.y + frame.sh(self.clear_search_rect.y - self.box_rect.y),
            frame.sw(self.clear_search_rect.width),
            frame.sh(self.clear_search_rect.height),
        )
        clr_hover = self.clear_search_rect.collidepoint(mx, my)
        pygame.draw.rect(
            frame.target,
            (85, 50, 55) if clr_hover else (45, 55, 68),
            clr_s,
            border_radius=frame.inner_radius,
        )
        clr_lbl = bold_font.render("X", frame.antialias, (215, 225, 235))
        frame.target.blit(
            clr_lbl,
            (
                clr_s.centerx - clr_lbl.get_width() // 2,
                clr_s.centery - clr_lbl.get_height() // 2,
            ),
        )

        # 2. Clickable Tag Filter Strip
        self._draw_tag_filter_strip(frame, box_s)

        # 3. Clipped Scrollable Manuscript List
        max_label_w = max(12, frame.sw(self.list_rect.width) - frame.sw(12))
        item_pad_x = frame.sw(4)

        def _draw_row(
            clip_surf: pygame.Surface,
            row_rect: pygame.Rect,
            index: int,
            is_hovered: bool,
        ) -> None:
            entry = self.entries[index]
            filename = str(entry["filename"])
            tags: List[str] = entry.get("tags", [])
            tag_suffix = (
                "  [" + ", ".join(f"#{t}" for t in tags[:2]) + "]" if tags else ""
            )
            is_selected = index == self.selected_index

            if is_selected:
                pygame.draw.rect(
                    clip_surf, (42, 74, 86), row_rect, border_radius=frame.inner_radius
                )
                pygame.draw.rect(
                    clip_surf,
                    (0, 225, 165),
                    row_rect,
                    width=frame.border_w,
                    border_radius=frame.inner_radius,
                )
                text_color: ColorRGB = (0, 245, 180)
                prefix = "* "
            elif is_hovered:
                pygame.draw.rect(
                    clip_surf, (45, 62, 80), row_rect, border_radius=frame.inner_radius
                )
                pygame.draw.rect(
                    clip_surf,
                    (0, 180, 135),
                    row_rect,
                    width=frame.border_w,
                    border_radius=frame.inner_radius,
                )
                text_color = (0, 220, 155)
                prefix = "> "
            else:
                pygame.draw.rect(
                    clip_surf, (32, 42, 55), row_rect, border_radius=frame.inner_radius
                )
                text_color = (195, 210, 225)
                prefix = "  "

            label_str = fit_text(
                f"{prefix}{filename}{tag_suffix}",
                body_font,
                max_label_w,
                ellipsis=True,
            )
            file_surf = body_font.render(label_str, frame.antialias, text_color)
            ty = (
                row_rect.y
                + max(0, (row_rect.height - file_surf.get_height()) // 2)
                + frame.pixel_y_nudge
            )
            clip_surf.blit(file_surf, (item_pad_x, ty))

        empty_msg = (
            "(No matching manuscripts)"
            if (self.search_query or self.active_tag_filter)
            else "(No manuscripts found)"
        )
        self.scroll_list.draw_items(
            frame=frame,
            item_count=len(self.entries),
            draw_row=_draw_row,
            empty_text=empty_msg,
            empty_color=(140, 155, 165),
            track_color=(40, 50, 65),
            thumb_color=(120, 144, 156),
        )

        # 4. Selected File Metadata & Inline Tag Editor Bar
        entry = self.selected_entry
        if entry is not None:
            if self.is_editing_tags:
                self.tag_edit_input.draw(frame)
            else:
                wc = int(entry.get("word_count", 0))
                tags = entry.get("tags", [])
                tags_disp = (
                    " ".join(f"#{t}" for t in tags) if tags else "no tags"
                )
                meta_text = fit_text(
                    f"{wc}w | {tags_disp}",
                    body_font,
                    max(12, frame.sw(self.meta_bar_rect.width) - frame.sw(4)),
                    ellipsis=True,
                )
                meta_surf = body_font.render(
                    meta_text, frame.antialias, (165, 205, 215)
                )
                frame.target.blit(
                    meta_surf,
                    (
                        box_s.x + frame.sw(self.meta_bar_rect.x - self.box_rect.x),
                        box_s.y
                        + frame.sh(self.meta_bar_rect.y - self.box_rect.y + 2),
                    ),
                )

            btn_s = pygame.Rect(
                box_s.x + frame.sw(self.edit_tags_btn_rect.x - self.box_rect.x),
                box_s.y + frame.sh(self.edit_tags_btn_rect.y - self.box_rect.y),
                frame.sw(self.edit_tags_btn_rect.width),
                frame.sh(self.edit_tags_btn_rect.height),
            )
            btn_hover = self.edit_tags_btn_rect.collidepoint(mx, my)
            btn_bg = (
                (0, 165, 125)
                if self.is_editing_tags
                else ((58, 86, 106) if btn_hover else (42, 62, 78))
            )
            pygame.draw.rect(
                frame.target, btn_bg, btn_s, border_radius=frame.inner_radius
            )
            btn_lbl = bold_font.render(
                "SAVE" if self.is_editing_tags else "+ TAG",
                frame.antialias,
                (235, 250, 245),
            )
            frame.target.blit(
                btn_lbl,
                (
                    btn_s.centerx - btn_lbl.get_width() // 2,
                    btn_s.centery - btn_lbl.get_height() // 2,
                ),
            )