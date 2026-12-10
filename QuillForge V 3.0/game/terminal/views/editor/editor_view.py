"""Manuscript buffer editor view for the QuillForge CRT terminal."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

import pygame

from domain.contracts import ContractQueue
from domain.editor import (
    ManuscriptBuffer,
    generate_debug_manuscript,
    wrap_text_with_indices,
)
from domain.npc import SpecialJobCatalog
from engine.debug_manager import DebugAutofillDraft
from game.terminal.views.editor.editor_renderer import EditorRenderer
from ui_core.base_view import BaseView
from ui_core.clipboard import get_system_clipboard_text, set_system_clipboard_text
from ui_core.frame_context import FrameContext

__all__ = ["EditorView"]


class EditorView(BaseView):
    """Manuscript buffer editor supporting multi-contract queuing, special jobs, and Free Mode."""

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        font: Optional[pygame.font.Font] = None,
        font_bold: Optional[pygame.font.Font] = None,
        font_title: Optional[pygame.font.Font] = None,
    ) -> None:
        super().__init__(event_bus=event_bus)

        # Enable held-key repeat (300 ms initial delay, 40 ms repeat interval) for typing/arrows.
        pygame.key.set_repeat(300, 40)

        # Wire UI-tier clipboard bridge into headless ManuscriptBuffer
        ManuscriptBuffer.configure_clipboard(
            get_system_clipboard_text, set_system_clipboard_text
        )

        # ------------------------------------------------------------------
        # Core Sub-Components
        # ------------------------------------------------------------------
        self.buffer = ManuscriptBuffer()
        self.contracts = ContractQueue(emit_callback=self._emit)
        self.renderer = EditorRenderer(
            font=font, font_bold=font_bold, font_title=font_title
        )

        # Debug State: Copy/Paste Toggle (F12)
        self.debug_copy_paste_enabled: bool = False

        # ------------------------------------------------------------------
        # 320x180 Virtual Layout Geometry
        # ------------------------------------------------------------------
        # Right Control Column inside CRT glass (x: 243..289)
        self.col_x: int = 243
        self.col_w: int = 46
        self.chip_h: int = 8
        self.btn_h: int = 8

        # Mode / Slot Chips:
        #   y=51..59  -> [ FREE ]
        #   y=60..68  -> Dedicated Special Commission slot (bypasses 3-slot queue)
        #   y=69..95  -> Standard Contract slots 0..2 (8px height + 1px gap)
        self.free_chip_rect = pygame.Rect(self.col_x, 51, self.col_w, self.chip_h)
        self.special_chip_rect = pygame.Rect(self.col_x, 60, self.col_w, self.chip_h)

        # Action Buttons below divider (y=96)
        self.new_btn_rect = pygame.Rect(self.col_x, 97, self.col_w, self.btn_h)
        self.load_btn_rect = pygame.Rect(self.col_x, 106, self.col_w, self.btn_h)
        self.save_btn_rect = pygame.Rect(self.col_x, 115, self.col_w, self.btn_h)
        self.submit_btn_rect = pygame.Rect(self.col_x, 124, self.col_w, self.btn_h)
        self.abandon_btn_rect = pygame.Rect(self.col_x, 133, self.col_w, self.btn_h)
        self.debug_badge_rect = pygame.Rect(self.col_x, 142, self.col_w, 7)

        # Left Ruled Notebook Area (right of red margin line at x=44; 16 rows x 6px = 96px)
        self.start_x: int = 48
        self.base_y: int = 44
        self.line_height: int = 6
        self.total_visible_rows: int = 16
        self.max_editor_width: int = 186
        self.scrollbar_x: int = 236

        # ------------------------------------------------------------------
        # Input Dispatch Tables & EventBus Subscriptions
        # ------------------------------------------------------------------
        self._key_action_map: Dict[int, Callable[[List[Dict[str, Any]], int], None]] = {}
        self._ctrl_shortcuts: Dict[int, Callable[[], None]] = {}
        self._init_dispatch_tables()

        self.subscribe(DebugAutofillDraft, self._handle_debug_autofill_event)
        self.subscribe("DEBUG_AUTOFILL_DRAFT", self._handle_debug_autofill_event)
        self.subscribe("SET_ACTIVE_FILENAME", self._on_set_active_filename)
        self.subscribe("NEW_DRAFT_CONFIRMED", self._on_new_draft_confirmed)
        self.subscribe("SPECIAL_JOB_ACCEPTED", self._on_special_job_accepted)
        self.subscribe("SPECIAL_JOB_READY_TO_TURN_IN", self._on_special_job_cleared)
        self.subscribe("SPECIAL_JOB_COMPLETED", self._on_special_job_cleared)

    # ======================================================================
    # Backward-Compatible State Properties
    # ======================================================================

    @property
    def editor_text(self) -> str:
        return self.buffer.text

    @editor_text.setter
    def editor_text(self, value: str) -> None:
        self.buffer.set_text(value)

    @property
    def cursor_index(self) -> int:
        return self.buffer.cursor_index

    @cursor_index.setter
    def cursor_index(self, value: int) -> None:
        self.buffer.cursor_index = value

    @property
    def scroll_offset(self) -> int:
        return self.buffer.scroll_offset

    @scroll_offset.setter
    def scroll_offset(self, value: int) -> None:
        self.buffer.scroll_offset = value

    @property
    def active_contracts(self) -> List[Dict[str, Any]]:
        return self.contracts.active_contracts

    @active_contracts.setter
    def active_contracts(self, value: List[Dict[str, Any]]) -> None:
        self.contracts.active_contracts = value

    @property
    def active_contract_index(self) -> Optional[int]:
        return self.contracts.active_contract_index

    @active_contract_index.setter
    def active_contract_index(self, value: Optional[int]) -> None:
        self.contracts.active_contract_index = value

    @property
    def special_contract(self) -> Optional[Dict[str, Any]]:
        return self.contracts.special_contract

    @special_contract.setter
    def special_contract(self, value: Optional[Dict[str, Any]]) -> None:
        self.contracts.special_contract = value

    @property
    def special_slot_selected(self) -> bool:
        return self.contracts.is_special_slot_active

    @special_slot_selected.setter
    def special_slot_selected(self, value: bool) -> None:
        self.contracts.special_slot_selected = bool(
            value and self.contracts.special_contract
        )

    @property
    def active_contract(self) -> Optional[Dict[str, Any]]:
        return self.contracts.active_contract

    @property
    def current_filename(self) -> str:
        return self.contracts.current_filename

    @current_filename.setter
    def current_filename(self, value: str) -> None:
        self.contracts.current_filename = value

    # ======================================================================
    # EventBus & Contract Queue API
    # ======================================================================

    def _emit(self, event_name: str, **kwargs: Any) -> None:
        """Forwards ``ContractQueue`` and view events onto ``self.event_bus``."""
        self.emit(event_name, **kwargs)

    def set_active_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        """Hydrates the standard contract queue from persistent ``SaveManager`` state."""
        self.contracts.set_active_contracts(contracts)

    def set_special_contract(
        self, contract: Optional[Dict[str, Any]], select: bool = True
    ) -> None:
        """Hydrates or clears the dedicated NPC Special Commission slot."""
        self.contracts.set_special_contract(contract, select=select)

    def clear_special_contract(self) -> None:
        """Clears the dedicated NPC Special Commission slot."""
        self.contracts.clear_special_contract()

    def add_contract(
        self, contract: Dict[str, Any], abandon_oldest: bool = False
    ) -> None:
        """Adds a contract to the appropriate slot, optionally displacing the oldest slot."""
        self.contracts.add_contract(contract, abandon_oldest=abandon_oldest)

    def abandon_current_contract(self) -> None:
        """Removes the currently selected contract (special or standard) from the queue."""
        self.contracts.abandon_current_contract()

    def remove_completed_contract(self, contract: Dict[str, Any]) -> None:
        """Removes a newly submitted/graded contract from its active slot."""
        self.contracts.remove_completed_contract(contract)

    def set_contract(self, contract: Optional[Dict[str, Any]]) -> None:
        """Queues ``contract`` (if provided) and resets the editor buffer to a blank page."""
        if contract:
            self.contracts.add_contract(contract)
        self.buffer.set_text("")
        self.buffer.cursor_index = 0
        self.buffer.scroll_offset = 0

    def reset(
        self, text: str = "", contract: Optional[Dict[str, Any]] = None
    ) -> None:
        """Loads ``text`` into the buffer, optionally activating ``contract``, and resets scroll."""
        if contract:
            self.contracts.add_contract(contract)
        self.buffer.set_text(text)
        self.buffer.cursor_index = 0
        self.buffer.scroll_offset = 0

    def start_new_draft(self) -> None:
        """Clears the manuscript buffer and resets filename while staying on the active slot."""
        self.buffer.set_text("")
        self.buffer.cursor_index = 0
        self.buffer.scroll_offset = 0
        self.contracts.current_filename = "untitled_draft"
        self.contracts.autosave_timer = 0

    def _request_new_file(self) -> None:
        """Starts a new blank draft immediately if empty, or opens ``SaveAsModal(mode='NEW')``."""
        if not self.buffer.text.strip():
            self.start_new_draft()
            return

        self._emit(
            "OPEN_SAVE_AS_DIALOG",
            current_filename=self.contracts.current_filename,
            text_content=self.buffer.text,
            contract=self.active_contract,
            mode="NEW",
        )

    def _on_new_draft_confirmed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``NEW_DRAFT_CONFIRMED`` by clearing the editor for a fresh draft."""
        self.start_new_draft()

    def _on_set_active_filename(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Updates ``current_filename`` when a file is loaded or saved via modal dialogs."""
        data = payload if isinstance(payload, dict) else kwargs
        filename = data.get("filename")
        if filename:
            self.contracts.current_filename = filename

    def _on_special_job_accepted(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Populates and selects the dedicated Special Commission slot when accepted from an NPC."""
        data = payload if isinstance(payload, dict) else kwargs
        contract = data.get("contract")
        if not isinstance(contract, dict):
            job_id = str(
                data.get("job_id") or data.get("special_job_id") or ""
            ).strip()
            if job_id:
                try:
                    job = SpecialJobCatalog().get(job_id)
                    if job is not None:
                        contract = job.to_contract_dict()
                except Exception:
                    contract = None

        if isinstance(contract, dict) and contract:
            self.contracts.set_special_contract(contract, select=True)

    def _on_special_job_cleared(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Clears the dedicated Special Commission slot once marked ready to turn in or completed."""
        self.contracts.clear_special_contract()

    def _handle_debug_autofill_event(
        self, event: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Unpacks typed ``DebugAutofillDraft`` or legacy string payloads."""
        if hasattr(event, "quality"):
            quality = str(event.quality)
        elif isinstance(event, dict):
            quality = str(event.get("quality", "sub-par"))
        else:
            quality = str(kwargs.get("quality", "sub-par"))
        self._on_debug_autofill(quality)

    def _on_debug_autofill(self, quality: str = "sub-par") -> None:
        """Replaces buffer text with a synthetic debug manuscript matching ``quality``."""
        draft_text = generate_debug_manuscript(self.active_contract, quality=quality)
        self.buffer.set_text(draft_text)
        self.buffer.cursor_index = len(self.buffer.text)
        self._scroll_to_cursor(self._get_ms_start())

    # ======================================================================
    # Debug Clipboard & Shortcuts
    # ======================================================================

    def _toggle_debug_copy_paste(self) -> None:
        """Toggles F12 debug clipboard shortcuts (``Ctrl+C`` / ``Ctrl+V``) on or off."""
        self.debug_copy_paste_enabled = not self.debug_copy_paste_enabled
        status = "ENABLED" if self.debug_copy_paste_enabled else "DISABLED"
        print(f"[EditorView Debug] Copy/Paste {status} via F12")
        self._emit("DEBUG_NOTIFICATION", message=f"Copy/Paste {status}")

    def _handle_paste_shortcut(self) -> None:
        """Inserts normalized system clipboard text at the caret when debug paste is active."""
        if not self.debug_copy_paste_enabled:
            return
        pasted_text = self.buffer.get_clipboard_text()
        if pasted_text:
            pasted_text = pasted_text.replace("\r\n", "\n").replace("\r", "\n")
            self.buffer.insert_text(pasted_text)
            self._scroll_to_cursor(self._get_ms_start())

    def _handle_copy_shortcut(self) -> None:
        """Copies the full manuscript buffer to the system clipboard when debug copy is active."""
        if self.debug_copy_paste_enabled and self.buffer.text:
            self.buffer.set_clipboard_text(self.buffer.text)

    # ======================================================================
    # Layout & Buffer Geometry Helpers
    # ======================================================================

    def _get_wrapped_lines(self) -> List[Dict[str, Any]]:
        """Returns wrapped manuscript lines calculated against the renderer's active font."""
        active_font, active_max_w = self.renderer.get_active_font_and_width(
            self.max_editor_width
        )
        return self.buffer.get_wrapped_lines(active_font, active_max_w)

    def _scroll_to_cursor(
        self, ms_start: int, lines: Optional[List[Dict[str, Any]]] = None
    ) -> None:
        """Adjusts ``buffer.scroll_offset`` so the caret row remains within visible paper rows."""
        active_font, active_max_w = self.renderer.get_active_font_and_width(
            self.max_editor_width
        )
        target_lines = (
            lines
            if lines is not None
            else self.buffer.get_wrapped_lines(active_font, active_max_w)
        )
        self.buffer.auto_scroll_to_cursor(
            active_font, self._get_max_visible_lines(ms_start), target_lines
        )

    def _get_ms_start(self) -> int:
        """Computes the first ruled row index available for manuscript body text."""
        if self.active_contract:
            topic = str(
                self.active_contract.get(
                    "topic", self.active_contract.get("title", "General Prompt")
                )
            )
            prompt_str = f"Prompt: {topic}"
            active_font, active_max_w = self.renderer.get_active_font_and_width(
                self.max_editor_width
            )
            prompt_lines = wrap_text_with_indices(
                prompt_str, active_font, active_max_w
            )
            return min(5, 1 + len(prompt_lines))
        return 1

    def _get_max_visible_lines(self, ms_start: int) -> int:
        """Returns the number of ruled rows available below the header and prompt block."""
        return max(1, self.total_visible_rows - ms_start)

    def _get_contract_chip_rect(self, index: int) -> pygame.Rect:
        """Returns the 320x180 virtual hitbox for queued standard contract chip ``index``."""
        return pygame.Rect(self.col_x, 69 + (index * 9), self.col_w, self.chip_h)

    # ======================================================================
    # Keyboard Dispatch Tables & Handlers
    # ======================================================================

    def _init_dispatch_tables(self) -> None:
        """Populates navigation/editing key handlers and ``Ctrl+<key>`` shortcut maps."""
        self._key_action_map = {
            pygame.K_LEFT: self._handle_key_left,
            pygame.K_RIGHT: self._handle_key_right,
            pygame.K_UP: self._handle_key_up,
            pygame.K_DOWN: self._handle_key_down,
            pygame.K_HOME: self._handle_key_home,
            pygame.K_END: self._handle_key_end,
            pygame.K_PAGEUP: self._handle_key_pageup,
            pygame.K_PAGEDOWN: self._handle_key_pagedown,
            pygame.K_BACKSPACE: self._handle_key_backspace,
            pygame.K_DELETE: self._handle_key_delete,
            pygame.K_RETURN: self._handle_key_enter,
            pygame.K_KP_ENTER: self._handle_key_enter,
        }

        self._ctrl_shortcuts = {
            pygame.K_n: self._request_new_file,
            pygame.K_s: lambda: self._emit(
                "OPEN_SAVE_AS_DIALOG",
                current_filename=self.contracts.current_filename,
                text_content=self.buffer.text,
                contract=self.active_contract,
                mode="SAVE",
            ),
            pygame.K_l: lambda: self._emit("OPEN_FILE_BROWSER"),
            pygame.K_v: self._handle_paste_shortcut,
            pygame.K_c: self._handle_copy_shortcut,
        }

    def _handle_key_left(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        self.buffer.cursor_index = max(0, self.buffer.cursor_index - 1)
        self._scroll_to_cursor(ms_start, lines)

    def _handle_key_right(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        self.buffer.cursor_index = min(
            len(self.buffer.text), self.buffer.cursor_index + 1
        )
        self._scroll_to_cursor(ms_start, lines)

    def _handle_key_up(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        active_font, _ = self.renderer.get_active_font_and_width(self.max_editor_width)
        self.buffer.cursor_index = self.buffer.move_cursor_vertically(
            active_font, lines, -1
        )
        self._scroll_to_cursor(ms_start, lines)

    def _handle_key_down(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        active_font, _ = self.renderer.get_active_font_and_width(self.max_editor_width)
        self.buffer.cursor_index = self.buffer.move_cursor_vertically(
            active_font, lines, 1
        )
        self._scroll_to_cursor(ms_start, lines)

    def _handle_key_home(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        active_font, _ = self.renderer.get_active_font_and_width(self.max_editor_width)
        l_idx, _, _ = self.buffer.get_cursor_line_and_x(active_font, lines)
        if lines and 0 <= l_idx < len(lines):
            self.buffer.cursor_index = lines[l_idx]["start_idx"]
        self._scroll_to_cursor(ms_start, lines)

    def _handle_key_end(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        active_font, _ = self.renderer.get_active_font_and_width(self.max_editor_width)
        l_idx, _, _ = self.buffer.get_cursor_line_and_x(active_font, lines)
        if lines and 0 <= l_idx < len(lines):
            self.buffer.cursor_index = lines[l_idx]["end_idx"]
        self._scroll_to_cursor(ms_start, lines)

    def _handle_key_pageup(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        self.buffer.scroll_offset = max(0, self.buffer.scroll_offset - 6)

    def _handle_key_pagedown(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        self.buffer.scroll_offset += 6

    def _handle_key_backspace(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        self.buffer.backspace()
        self._scroll_to_cursor(ms_start)

    def _handle_key_delete(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        self.buffer.delete()
        self._scroll_to_cursor(ms_start)

    def _handle_key_enter(self, lines: List[Dict[str, Any]], ms_start: int) -> None:
        self.buffer.insert_newline()
        self._scroll_to_cursor(ms_start)

    # ======================================================================
    # Input, Update & Single-Pass FrameContext Rendering
    # ======================================================================

    def _handle_mouse_click(self, mx: int, my: int, ms_start: int) -> bool:
        """Handles left-click selection across mode chips, action buttons, and paper."""
        if self.free_chip_rect.collidepoint(mx, my):
            self.contracts.select_free_mode()
            return True

        if (
            self.contracts.special_contract is not None
            and self.special_chip_rect.collidepoint(mx, my)
        ):
            self.contracts.select_special_slot()
            return True

        for i, _ in enumerate(self.contracts.active_contracts):
            if self._get_contract_chip_rect(i).collidepoint(mx, my):
                self.contracts.select_contract_slot(i)
                return True

        button_actions = [
            (self.new_btn_rect, True, self._request_new_file),
            (self.load_btn_rect, True, lambda: self._emit("OPEN_FILE_BROWSER")),
            (
                self.save_btn_rect,
                True,
                lambda: self._emit(
                    "OPEN_SAVE_AS_DIALOG",
                    current_filename=self.contracts.current_filename,
                    text_content=self.buffer.text,
                    contract=self.active_contract,
                    mode="SAVE",
                ),
            ),
            (
                self.submit_btn_rect,
                self.active_contract is not None,
                lambda: self._emit(
                    "OPEN_SAVE_AS_DIALOG",
                    current_filename=self.contracts.current_filename,
                    text_content=self.buffer.text,
                    contract=self.active_contract,
                    mode="SUBMIT",
                ),
            ),
            (
                self.abandon_btn_rect,
                self.active_contract is not None,
                self.abandon_current_contract,
            ),
        ]

        for btn_rect, condition, action in button_actions:
            if condition and btn_rect.collidepoint(mx, my):
                action()
                return True

        max_visible = self._get_max_visible_lines(ms_start)
        paper_rect = pygame.Rect(
            self.start_x,
            self.base_y + (ms_start * self.line_height),
            self.max_editor_width,
            max_visible * self.line_height,
        )
        if paper_rect.collidepoint(mx, my):
            click_screen_line = int((my - self.base_y) // self.line_height)
            click_ms_line = click_screen_line - ms_start + self.buffer.scroll_offset
            click_x = max(0, mx - self.start_x)
            active_font, active_max_w = self.renderer.get_active_font_and_width(
                self.max_editor_width
            )
            lines = self.buffer.get_wrapped_lines(active_font, active_max_w)
            self.buffer.cursor_index = self.buffer.click_to_cursor_idx(
                active_font,
                click_x,
                click_ms_line,
                lines,
                scale_factor=self.renderer.click_scale,
            )
            return True

        return False

    def update(self, dt: float) -> None:
        """Advances the background autosave timer while manuscript text is non-empty."""
        self.contracts.update(int(dt), self.buffer.text)

    def process_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> bool:
        """Processes keyboard, text-input, scroll-wheel, and mouse-click events."""
        ms_start = self._get_ms_start()
        mx, my = virtual_mouse_pos

        if event.type == pygame.MOUSEWHEEL:
            self.buffer.scroll_offset = max(0, self.buffer.scroll_offset - event.y)
            return True

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_F12:
                self._toggle_debug_copy_paste()
                return True

            if event.mod & pygame.KMOD_CTRL:
                shortcut_action = self._ctrl_shortcuts.get(event.key)
                if shortcut_action:
                    shortcut_action()
                    return True

            action_handler = self._key_action_map.get(event.key)
            if action_handler:
                action_handler(self._get_wrapped_lines(), ms_start)
                return True

        elif event.type == pygame.TEXTINPUT:
            self.buffer.insert_text(event.text)
            self._scroll_to_cursor(ms_start)
            return True

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            return self._handle_mouse_click(mx, my, ms_start)

        return False

    def draw(self, frame: FrameContext) -> None:
        """Renders the editor sidebar and ruled notebook paper in a single pass."""
        self.renderer.draw(self, frame)

    # ======================================================================
    # Legacy Dual-Pass Compatibility Shims
    # ======================================================================

    def render_high_res(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
    ) -> None:
        """Legacy Pass 2 high-res projection shim."""
        self.draw(
            FrameContext.for_screen(
                surface,
                virtual_mouse_pos=virtual_mouse_pos,
                scale=scale,
                offset=offset,
            )
        )

    def render(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        **kwargs: Any,
    ) -> None:
        """Legacy Pass 1 320x180 fallback shim."""
        self.draw(FrameContext.for_fallback(surface, virtual_mouse_pos))