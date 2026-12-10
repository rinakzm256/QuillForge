"""Modal overlay for naming a manuscript prior to saving, submitting, or starting a new file.

Single Responsibility:
    Captures and validates a local draft filename inside the 320x180 CRT terminal,
    supporting three distinct workflows:
        * `"SAVE"`: Persists the draft to ``data/in_progress/`` and updates the active filename.
        * `"SUBMIT"`: Saves the draft and emits ``SUBMIT_MANUSCRIPT`` for evaluation.
        * `"NEW"`: Prompts before clearing the editor buffer, offering **SAVE**,
          **DON'T SAVE**, and **CANCEL** actions.

EventBus Emissions:
    * ``SET_ACTIVE_FILENAME``: Updates ``EditorView.current_filename`` upon save.
    * ``AUTOSAVE_TRIGGERED``: Writes ``<filename>.txt`` and ``<filename>.meta.json``.
    * ``SUBMIT_MANUSCRIPT``: Initiates grading when ``mode == "SUBMIT"``.
    * ``NEW_DRAFT_CONFIRMED``: Signals ``EditorView`` to clear the buffer when
      ``mode == "NEW"`` and the user selects **SAVE** or **DON'T SAVE**.
    * ``SAVE_AS_DISMISSED``: Closes the modal overlay.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

import pygame

from ..core import (
    BTN_DANGER,
    BTN_DISABLED,
    BTN_NEUTRAL,
    BTN_PRIMARY,
    MODAL_THEME_TEAL,
    BaseModal,
    PillButton,
    RenderContext,
    TextInputField,
    get_font_cache,
)

__all__ = ["SaveAsModal"]


class SaveAsModal(BaseModal):
    """Modal overlay allowing the user to name and save a manuscript on the CRT terminal.

    Attributes:
        text_content (str): Snapshot of the editor text at the moment the dialog opened.
        contract (Optional[Dict[str, Any]]): Active contract payload attached to the draft.
        mode (str): Workflow mode (`"SAVE"`, `"SUBMIT"`, or `"NEW"`).
        error_msg (str): Inline validation message shown when attempting to save a blank name.
        text_input (TextInputField): Sanitized filename input widget.
    """

    def __init__(
        self,
        event_bus: Any,
        current_filename: str = "untitled_draft",
        text_content: str = "",
        contract: Optional[Dict[str, Any]] = None,
        mode: str = "SAVE",
    ) -> None:
        """Initializes the filename prompt modal for SAVE, SUBMIT, or NEW workflows.

        Args:
            event_bus: Central pub/sub `EventBus` instance.
            current_filename: Current active filename stem (pre-filled unless `"untitled_draft"`).
            text_content: Manuscript text body to persist on save.
            contract: Optional active contract metadata to serialize alongside the draft.
            mode: One of `"SAVE"`, `"SUBMIT"`, or `"NEW"`.
        """
        self.text_content = text_content
        self.contract = contract
        self.mode = mode  # "SAVE", "SUBMIT", or "NEW"
        self.error_msg: str = ""

        # Centered within 320x180 CRT glass (x: 28..292, y: 24..156)
        box_rect = pygame.Rect(46, 42, 228, 92)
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
            subtitle="Enter a filename (.txt will be added automatically):",
            subtitle_offset_y=17.5,
        )

        self.input_box_rect = pygame.Rect(
            self.box_rect.x + 8,
            self.box_rect.y + 29,
            self.box_rect.width - 16,
            16,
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

        confirm_label = "SUBMIT" if self.mode == "SUBMIT" else "SAVE"

        if self.mode == "NEW":
            # Three-button footer: [ SAVE ] [ DON'T SAVE ] [ CANCEL ]
            self.confirm_btn = pygame.Rect(
                self.box_rect.right - 164,
                self.box_rect.bottom - 22,
                44,
                15,
            )
            self.dont_save_btn = pygame.Rect(
                self.box_rect.right - 116,
                self.box_rect.bottom - 22,
                66,
                15,
            )
            self.cancel_btn = pygame.Rect(
                self.box_rect.right - 46,
                self.box_rect.bottom - 22,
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
                self.box_rect.bottom - 22,
                48,
                15,
            )
            self.cancel_btn = pygame.Rect(
                self.box_rect.right - 54,
                self.box_rect.bottom - 22,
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

    def _sync_confirm_style(self) -> None:
        """Updates confirm button palette to reflect whether the filename is non-blank."""
        self.confirm_button.style = (
            BTN_PRIMARY if self.text_input.is_valid else BTN_DISABLED
        )

    def _on_input_change(self, _value: str) -> None:
        """Clears validation errors and refreshes confirm button styling on edit."""
        self.error_msg = ""
        self._sync_confirm_style()

    def _on_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        """Routes keyboard typing, backspace, and Enter keystrokes to `TextInputField`."""
        return self.text_input.handle_event(event)

    def _confirm_save(self) -> None:
        """Validates filename and emits save, submit, or new-draft events onto `EventBus`."""
        final_name = self.filename_input.strip()
        if not final_name:
            self.error_msg = "FILENAME CANNOT BE BLANK!"
            return

        # 1. Update active editor filename
        self.emit("SET_ACTIVE_FILENAME", filename=final_name)

        # 2. Save manuscript draft and contract sidecar to data/in_progress
        self.emit(
            "AUTOSAVE_TRIGGERED",
            filename=final_name,
            content=self.text_content,
            contract=self.contract,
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

    def _draw_content(
        self, surface: pygame.Surface, ctx: RenderContext, box_s: pygame.Rect
    ) -> None:
        """Renders the filename input box and any validation error message."""
        self._sync_confirm_style()
        self.text_input.render(surface, ctx)

        if self.error_msg:
            warn_font = get_font_cache().get("bold", ctx)
            err_surf = warn_font.render(
                self.error_msg, ctx.antialias, (255, 90, 90)
            )
            surface.blit(err_surf, (box_s.x + ctx.sw(8), box_s.y + ctx.sh(48.5)))