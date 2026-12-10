"""Modal overlay for browsing, loading, and deleting local .txt manuscripts.

Single Responsibility:
    Displays a scrollable list of saved manuscripts from ``data/in_progress/`` (or
    read-only published works from ``data/portfolio/``), allowing the player to select
    a file and trigger **LOAD**, **DELETE** (in-progress drafts only), or **CANCEL**
    from the modal footer.

EventBus Emissions:
    * ``LOAD_LOCAL_FILE``: Emitted with ``filename``, ``content``, and ``contract``
      when the player loads a selected manuscript.
    * ``REQUEST_DELETE_DRAFT``: Emitted with ``filename`` when the player clicks
      **DELETE** on an in-progress draft (handled by ``TerminalOS`` to open
      ``ConfirmDeleteModal``).
    * ``FILE_BROWSER_DISMISSED``: Emitted when the player cancels, closes, or loads a file.
"""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

import pygame

from ..core import (
    BTN_CLOSE,
    BTN_DANGER,
    BTN_DISABLED,
    BTN_NEUTRAL,
    BTN_PRIMARY,
    MODAL_THEME_SLATE,
    BaseModal,
    PillButton,
    RenderContext,
    ScrollList,
    fit_text,
    get_font_cache,
)

__all__ = ["FileBrowserModal"]


class FileBrowserModal(BaseModal):
    """Modal overlay allowing the user to select, load, or delete local .txt manuscripts.

    Attributes:
        file_io_manager (Any): Disk I/O service providing `get_file_list` and `read_file`.
        is_portfolio (bool): `True` when browsing read-only published portfolio works.
        file_list (List[str]): Ordered list of `.txt` filenames in the target folder.
        selected_index (Optional[int]): Currently highlighted list row index, or `None`.
        scroll_list (ScrollList): Scrollable list container widget.
    """

    def __init__(
        self, event_bus: Any, file_io_manager: Any, is_portfolio: bool = False
    ) -> None:
        """Initializes the file browser list, selection state, and footer buttons.

        Args:
            event_bus: Central pub/sub `EventBus` instance.
            file_io_manager: `FileIOManager` instance used to list and read manuscripts.
            is_portfolio: When `True`, browses `data/portfolio/` without delete controls.
        """
        self.file_io_manager = file_io_manager
        self.is_portfolio = is_portfolio
        self.file_list: List[str] = self.file_io_manager.get_file_list(
            is_portfolio=self.is_portfolio
        )
        self.selected_index: Optional[int] = 0 if self.file_list else None
        self._last_click_idx: Optional[int] = None
        self._last_click_ticks: int = 0

        # Centered within 320x180 CRT glass (x: 28..292, y: 24..156)
        box_rect = pygame.Rect(42, 30, 236, 120)
        title_text = (
            "PORTFOLIO ARCHIVE" if self.is_portfolio else "IN-PROGRESS MANUSCRIPTS"
        )

        super().__init__(
            event_bus=event_bus,
            box_rect=box_rect,
            title=title_text,
            dismiss_event="FILE_BROWSER_DISMISSED",
            theme=MODAL_THEME_SLATE,
            divider_offset_y=19.0,
        )

        self.close_btn = pygame.Rect(
            self.box_rect.right - 18, self.box_rect.y + 5, 13, 13
        )
        self.list_rect = pygame.Rect(
            self.box_rect.x + 8,
            self.box_rect.y + 22,
            self.box_rect.width - 18,
            self.box_rect.height - 44,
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

        # Footer Buttons: [ LOAD ] ([ DELETE ]) [ CANCEL ]
        footer_y = self.box_rect.bottom - 19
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
            style=BTN_PRIMARY if self.selected_filename else BTN_DISABLED,
        )
        self.delete_button = PillButton(
            rect=self.delete_btn,
            label="DELETE",
            on_click=self._request_delete_selected,
            style=BTN_DANGER if self.selected_filename else BTN_DISABLED,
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

    @property
    def scroll_offset(self) -> int:
        """Current vertical scroll offset in 320x180 virtual pixels."""
        return self.scroll_list.scroll_offset

    @scroll_offset.setter
    def scroll_offset(self, value: int) -> None:
        self.scroll_list.scroll_offset = value

    @property
    def selected_filename(self) -> Optional[str]:
        """Optional[str]: Currently selected `.txt` filename, or `None` if list is empty."""
        if (
            self.selected_index is not None
            and 0 <= self.selected_index < len(self.file_list)
        ):
            return self.file_list[self.selected_index]
        return None

    def _sync_button_styles(self) -> None:
        """Enables or disables footer action buttons based on whether a row is selected."""
        has_selection = self.selected_filename is not None
        self.load_button.style = BTN_PRIMARY if has_selection else BTN_DISABLED
        self.delete_button.style = BTN_DANGER if has_selection else BTN_DISABLED

    def refresh_files(self) -> None:
        """Reloads the file list from disk and clamps `selected_index` and scroll bounds."""
        self.file_list = self.file_io_manager.get_file_list(
            is_portfolio=self.is_portfolio
        )
        if not self.file_list:
            self.selected_index = None
            self.scroll_list.scroll_offset = 0
        else:
            if self.selected_index is None:
                self.selected_index = 0
            else:
                self.selected_index = min(
                    self.selected_index, len(self.file_list) - 1
                )
        self._sync_button_styles()

    def _load_selected(self) -> None:
        """Reads the selected manuscript from disk, emits `LOAD_LOCAL_FILE`, and closes."""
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
        """Emits `REQUEST_DELETE_DRAFT` to open the confirmation modal for the selected draft."""
        if self.is_portfolio:
            return
        filename = self.selected_filename
        if not filename:
            return
        self.emit("REQUEST_DELETE_DRAFT", filename=filename)

    def _on_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        """Handles mousewheel scrolling, keyboard selection, and row click selection."""
        if self.scroll_list.handle_scroll(event, len(self.file_list)):
            return True

        if event.type == pygame.KEYDOWN and self.file_list:
            if event.key == pygame.K_UP:
                cur = self.selected_index if self.selected_index is not None else 0
                self.selected_index = max(0, cur - 1)
                self._sync_button_styles()
                return True
            if event.key == pygame.K_DOWN:
                cur = self.selected_index if self.selected_index is not None else 0
                self.selected_index = min(len(self.file_list) - 1, cur + 1)
                self._sync_button_styles()
                return True
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self._load_selected()
                return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            clicked_idx = self.scroll_list.get_clicked_index(
                virtual_mouse_pos, len(self.file_list)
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

        return False

    def _draw_content(
        self, surface: pygame.Surface, ctx: RenderContext, box_s: pygame.Rect
    ) -> None:
        """Renders the clipped manuscript list, selection highlight, and scrollbar."""
        self._sync_button_styles()
        body_font = get_font_cache().get("body", ctx)
        max_label_w = max(12, ctx.sw(self.list_rect.width) - ctx.sw(12))
        item_pad_x = ctx.sw(4)

        def _draw_row(
            clip_surf: pygame.Surface,
            row_rect: pygame.Rect,
            index: int,
            is_hovered: bool,
        ) -> None:
            filename = self.file_list[index]
            is_selected = index == self.selected_index

            if is_selected:
                pygame.draw.rect(
                    clip_surf, (42, 74, 86), row_rect, border_radius=ctx.inner_radius
                )
                pygame.draw.rect(
                    clip_surf,
                    (0, 225, 165),
                    row_rect,
                    width=ctx.border_w,
                    border_radius=ctx.inner_radius,
                )
                text_color = (0, 245, 180)
                prefix = "* "
            elif is_hovered:
                pygame.draw.rect(
                    clip_surf, (45, 62, 80), row_rect, border_radius=ctx.inner_radius
                )
                pygame.draw.rect(
                    clip_surf,
                    (0, 180, 135),
                    row_rect,
                    width=ctx.border_w,
                    border_radius=ctx.inner_radius,
                )
                text_color = (0, 220, 155)
                prefix = "> "
            else:
                pygame.draw.rect(
                    clip_surf, (32, 42, 55), row_rect, border_radius=ctx.inner_radius
                )
                text_color = (195, 210, 225)
                prefix = "  "

            label_str = fit_text(
                f"{prefix}{filename}", body_font, max_label_w, ellipsis=True
            )
            file_surf = body_font.render(label_str, ctx.antialias, text_color)
            ty = (
                row_rect.y
                + max(0, (row_rect.height - file_surf.get_height()) // 2)
                + ctx.pixel_y_nudge
            )
            clip_surf.blit(file_surf, (item_pad_x, ty))

        self.scroll_list.render_items(
            surface=surface,
            ctx=ctx,
            item_count=len(self.file_list),
            draw_row=_draw_row,
            empty_text="(No manuscripts found)",
            empty_color=(140, 155, 165),
            track_color=(40, 50, 65),
            thumb_color=(120, 144, 156),
        )