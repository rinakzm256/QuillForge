"""Modal overlay for naming and tagging a manuscript prior to saving or submitting."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import pygame

from ui_core.base_modal import MODAL_THEME_TEAL, BaseModal
from ui_core.button import (
    BTN_DANGER,
    BTN_DISABLED,
    BTN_NEUTRAL,
    BTN_PRIMARY,
    PillButton,
)
from ui_core.font_cache import get_font_cache
from ui_core.frame_context import FrameContext
from ui_core.text_input import TextInputField

__all__ = ["SaveAsModal"]


class SaveAsModal(BaseModal):
    """Modal overlay allowing the user to name, tag, and save a manuscript on the CRT terminal."""

    def __init__(
        self,
        event_bus: Any,
        current_filename: str = "untitled_draft",
        text_content: str = "",
        contract: Optional[Dict[str, Any]] = None,
        mode: str = "SAVE",
        initial_tags: Optional[List[str]] = None,
    ) -> None:
        self.text_content = text_content
        self.contract = contract
        self.mode = mode  # "SAVE", "SUBMIT", or "NEW"
        self.error_msg: str = ""
        self._active_field: str = "FILENAME"  # "FILENAME" or "TAGS"

        # Centered within 320x180 CRT glass (x: 28..292, y: 24..156)
        box_rect = pygame.Rect(46, 32, 228, 114)
        if self.mode == "SUBMIT":
            title_str = "NAMING MANUSCRIPT FOR SUBMISSION"
        elif self.mode == "NEW":
            title_str = "SAVE DRAFT BEFORE NEW?"
        else:
            title_str = "SAVE MANUSCRIPT AS"

        super().__init__(
            event_bus=event_bus,
            box_rect=box_rect,
            title=title_str,
            dismiss_event="SAVE_AS_DISMISSED",
            theme=MODAL_THEME_TEAL,
            subtitle="Filename (.txt added automatically):",
            subtitle_offset_y=17.0,
        )

        self.input_box_rect = pygame.Rect(
            self.box_rect.x + 8,
            self.box_rect.y + 27,
            self.box_rect.width - 16,
            15,
        )
        self.tags_box_rect = pygame.Rect(
            self.box_rect.x + 8,
            self.box_rect.y + 56,
            self.box_rect.width - 16,
            15,
        )

        initial_name = (
            current_filename if current_filename != "untitled_draft" else ""
        )
        self.text_input = TextInputField(
            rect=self.input_box_rect,
            initial_value=initial_name,
            max_length=30,
            on_change=self._on_input_change,
            on_submit=lambda _: self._confirm_save(),
        )

        derived_tags: List[str] = list(initial_tags) if initial_tags else []
        if not derived_tags and isinstance(contract, dict) and contract.get("genre"):
            genre_tag = str(contract.get("genre", "")).split("/")[0].strip().lower()
            if genre_tag:
                derived_tags = [genre_tag]

        self.tags_input = TextInputField(
            rect=self.tags_box_rect,
            initial_value=", ".join(derived_tags),
            max_length=48,
            on_change=lambda _: None,
            on_submit=lambda _: self._confirm_save(),
        )
        self._sync_field_focus()

        confirm_label = "SUBMIT" if self.mode == "SUBMIT" else "SAVE"

        if self.mode == "NEW":
            # Three-button footer: [ SAVE ] [ DON'T SAVE ] [ CANCEL ]
            self.confirm_btn = pygame.Rect(
                self.box_rect.right - 164,
                self.box_rect.bottom - 21,
                44,
                15,
            )
            self.dont_save_btn = pygame.Rect(
                self.box_rect.right - 116,
                self.box_rect.bottom - 21,
                66,
                15,
            )
            self.cancel_btn = pygame.Rect(
                self.box_rect.right - 46,
                self.box_rect.bottom - 21,
                38,
                15,
            )

            self.confirm_button = PillButton(
                rect=self.confirm_btn,
                label=confirm_label,
                on_click=self._confirm_save,
                style=BTN_PRIMARY if self.text_input.is_valid else BTN_DISABLED,
            )
            self.dont_save_button = PillButton(
                rect=self.dont_save_btn,
                label="DON'T SAVE",
                on_click=self._discard_and_new,
                style=BTN_DANGER,
            )
            self.cancel_button = PillButton(
                rect=self.cancel_btn,
                label="CANCEL",
                on_click=self.dismiss,
                style=BTN_NEUTRAL,
            )
            self.buttons = [
                self.confirm_button,
                self.dont_save_button,
                self.cancel_button,
            ]
        else:
            # Standard two-button footer: [ SAVE / SUBMIT ] [ CANCEL ]
            self.confirm_btn = pygame.Rect(
                self.box_rect.right - 106,
                self.box_rect.bottom - 21,
                48,
                15,
            )
            self.cancel_btn = pygame.Rect(
                self.box_rect.right - 54,
                self.box_rect.bottom - 21,
                46,
                15,
            )

            self.confirm_button = PillButton(
                rect=self.confirm_btn,
                label=confirm_label,
                on_click=self._confirm_save,
                style=BTN_PRIMARY if self.text_input.is_valid else BTN_DISABLED,
            )
            self.cancel_button = PillButton(
                rect=self.cancel_btn,
                label="CANCEL",
                on_click=self.dismiss,
                style=BTN_DANGER,
            )
            self.buttons = [self.confirm_button, self.cancel_button]

    @property
    def filename_input(self) -> str:
        """Current raw filename string entered in the input box."""
        return self.text_input.value

    @filename_input.setter
    def filename_input(self, value: str) -> None:
        self.text_input.value = value
        self._sync_confirm_style()

    def _sync_field_focus(self) -> None:
        if hasattr(self.text_input, "focused"):
            self.text_input.focused = self._active_field == "FILENAME"
        if hasattr(self.tags_input, "focused"):
            self.tags_input.focused = self._active_field == "TAGS"

    def _sync_confirm_style(self) -> None:
        """Updates confirm button palette to reflect whether the filename is non-blank."""
        self.confirm_button.style = (
            BTN_PRIMARY if self.text_input.is_valid else BTN_DISABLED
        )

    def _on_input_change(self, _value: str) -> None:
        """Clears validation errors and refreshes confirm button styling on edit."""
        self.error_msg = ""
        self._sync_confirm_style()

    def _parsed_tags(self) -> List[str]:
        tags: List[str] = []
        seen: set[str] = set()
        for raw in self.tags_input.value.split(","):
            t = raw.strip().lower().lstrip("#")
            if t and t not in seen:
                seen.add(t)
                tags.append(t[:18])
        return tags[:8]

    def _on_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        """Routes focus switching (Tab/click) and keystrokes to the active input field."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = virtual_mouse_pos
            if self.input_box_rect.collidepoint(mx, my):
                self._active_field = "FILENAME"
                self._sync_field_focus()
                return True
            if self.tags_box_rect.collidepoint(mx, my):
                self._active_field = "TAGS"
                self._sync_field_focus()
                return True

        if event.type == pygame.KEYDOWN and event.key == pygame.K_TAB:
            self._active_field = (
                "TAGS" if self._active_field == "FILENAME" else "FILENAME"
            )
            self._sync_field_focus()
            return True

        # Allow commas and spaces in the Tags field even when TextInputField filters punctuation
        if self._active_field == "TAGS":
            typed_char: Optional[str] = None
            if event.type == pygame.TEXTINPUT and event.text in (",", " "):
                typed_char = event.text
            elif event.type == pygame.KEYDOWN and getattr(event, "unicode", "") in (",", " "):
                typed_char = event.unicode

            if typed_char is not None:
                if len(self.tags_input.value) < self.tags_input.max_length:
                    self.tags_input.value += typed_char
                return True

        active_widget = (
            self.tags_input if self._active_field == "TAGS" else self.text_input
        )
        return active_widget.handle_event(event)

    def _confirm_save(self) -> None:
        """Validates filename and emits save, submit, or new-draft events onto ``EventBus``."""
        final_name = self.filename_input.strip()
        if not final_name:
            self.error_msg = "FILENAME CANNOT BE BLANK!"
            self._active_field = "FILENAME"
            self._sync_field_focus()
            return

        tags = self._parsed_tags()

        # 1. Update active editor filename
        self.emit("SET_ACTIVE_FILENAME", filename=final_name)

        # 2. Save manuscript draft, contract sidecar, and tags to data/in_progress
        self.emit(
            "AUTOSAVE_TRIGGERED",
            filename=final_name,
            content=self.text_content,
            contract=self.contract,
            tags=tags,
        )

        # 3. Mode-specific follow-up action
        if self.mode == "SUBMIT" and self.contract:
            self.emit(
                "SUBMIT_MANUSCRIPT",
                contract=self.contract,
                text=self.text_content,
                filename=final_name,
            )
        elif self.mode == "NEW":
            self.emit("NEW_DRAFT_CONFIRMED")

        self.dismiss()

    def _discard_and_new(self) -> None:
        """Discards unsaved changes, clears the editor for a new file, and dismisses."""
        self.emit("NEW_DRAFT_CONFIRMED")
        self.dismiss()

    def _draw_content(self, frame: FrameContext, box_s: pygame.Rect) -> None:
        """Renders the filename input box, optional tags input, and validation error."""
        self._sync_confirm_style()
        self.text_input.draw(frame)

        fonts = get_font_cache()
        body_font = fonts.get("body", frame)
        tag_lbl = body_font.render(
            "Tags (comma-separated, e.g. fantasy, draft):",
            frame.antialias,
            (175, 215, 215),
        )
        frame.target.blit(
            tag_lbl, (box_s.x + frame.sw(8), box_s.y + frame.sh(45.5))
        )
        self.tags_input.draw(frame)

        if self.error_msg:
            warn_font = fonts.get("bold", frame)
            err_surf = warn_font.render(
                self.error_msg, frame.antialias, (255, 90, 90)
            )
            frame.target.blit(
                err_surf, (box_s.x + frame.sw(8), box_s.y + frame.sh(74.5))
            )