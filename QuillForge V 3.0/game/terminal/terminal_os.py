"""Top-level CRT terminal overlay shell, tab bar router, and FrameContext compositor."""

from __future__ import annotations

import os
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

import pygame

from engine.entity_factory import WorldActionTriggered
from game.terminal.terminal_session import TerminalSession
from game.terminal.views import AchievementsView, EditorView, JobBoardView
from ui_core.base_modal import MODAL_THEME_DANGER, BaseModal
from ui_core.button import BTN_DANGER, BTN_NEUTRAL, BTN_PRIMARY, PillButton
from ui_core.font_cache import get_font_cache, wrap_text
from ui_core.frame_context import VIRTUAL_HEIGHT, VIRTUAL_WIDTH, FrameContext

__all__ = ["TerminalOS", "TAB_REGIONS", "TAB_BAR_Y_MIN", "TAB_BAR_Y_MAX"]

# Declarative tab hitbox regions in native (320x180) CRT header space: (tab_key, min_x, max_x)
TAB_REGIONS: List[Tuple[str, int, int]] = [
    ("JOB_BOARD", 44, 104),
    ("EDITOR", 105, 176),
    ("ACHIEVEMENTS", 177, 264),
]

TAB_BAR_Y_MIN: int = 22
TAB_BAR_Y_MAX: int = 44

# Compact bezel pill hitbox in native (320x180) space
TITLE_BTN_RECT_VIRTUAL = pygame.Rect(262, 6, 46, 10)


class _ConfirmExitFreewriteModal(BaseModal):
    """Native CRT modal prompting to save and requiring a second ESC press to exit."""

    def __init__(
        self,
        event_bus: Any,
        has_unsaved_text: bool,
        on_save_and_exit: Callable[[], None],
        on_exit_without_saving: Callable[[], None],
        on_dismiss: Callable[[], None],
    ) -> None:
        self.has_unsaved_text = has_unsaved_text
        self._on_save_and_exit = on_save_and_exit
        self._on_exit_without_saving = on_exit_without_saving
        self._on_dismiss_cb = on_dismiss

        box_rect = pygame.Rect(42, 42, 236, 96)
        super().__init__(
            event_bus=event_bus,
            box_rect=box_rect,
            title="RETURN TO TITLE SCREEN?",
            dismiss_event="FREEWRITE_EXIT_DISMISSED",
            theme=MODAL_THEME_DANGER,
            divider_offset_y=17.0,
            close_on_escape=False,  # 2nd ESC exits instead of cancelling
        )

        self.buttons = [
            PillButton(
                rect=pygame.Rect(50, 114, 68, 16),
                label="SAVE DRAFT",
                on_click=self._handle_save,
                style=BTN_PRIMARY,
            ),
            PillButton(
                rect=pygame.Rect(122, 114, 84, 16),
                label="[ESC] EXIT NOW",
                on_click=self._handle_exit,
                style=BTN_DANGER,
            ),
            PillButton(
                rect=pygame.Rect(210, 114, 60, 16),
                label="CANCEL",
                on_click=self.dismiss,
                style=BTN_NEUTRAL,
            ),
        ]

    def dismiss(self) -> None:
        super().dismiss()
        self._on_dismiss_cb()

    def _handle_save(self) -> None:
        super().dismiss()
        self._on_dismiss_cb()
        self._on_save_and_exit()

    def _handle_exit(self) -> None:
        super().dismiss()
        self._on_dismiss_cb()
        self._on_exit_without_saving()

    def _on_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                # Second ESC press confirms immediate exit to Title Screen
                self._handle_exit()
                return True
            if event.key == pygame.K_s:
                self._handle_save()
                return True
        return False

    def _draw_content(self, frame: FrameContext, box_s: pygame.Rect) -> None:
        target = frame.target
        fonts = get_font_cache()
        body_font = fonts.get("body", frame)
        bold_font = fonts.get("bold", frame)

        pad_x = frame.sw(8)
        max_w = box_s.width - (pad_x * 2)
        line_h = body_font.get_linesize()

        prompt = (
            "Save your draft before leaving Freewrite mode?"
            if self.has_unsaved_text
            else "Leave Freewrite mode and return to the Title Screen?"
        )
        hint = "Press [ESC] a second time to exit without saving."

        cy = box_s.y + frame.sh(22.0)
        for line in wrap_text(prompt, body_font, max_w):
            surf = body_font.render(line, frame.antialias, (230, 225, 220))
            target.blit(surf, (box_s.x + pad_x, cy))
            cy += line_h

        cy += max(4, int(3.0 * frame.scale)) if frame.high_res else 2
        for line in wrap_text(hint, bold_font, max_w):
            surf = bold_font.render(line, frame.antialias, (255, 175, 175))
            target.blit(surf, (box_s.x + pad_x, cy))
            cy += line_h


class TerminalOS:
    """Diegetic CRT desktop overlay hosting Job Board, Editor, and Community tabs."""

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        overlay_manager: Optional[Any] = None,
        width: int = VIRTUAL_WIDTH,
        height: int = VIRTUAL_HEIGHT,
    ) -> None:
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.overlay_manager = overlay_manager
        self.width: int = VIRTUAL_WIDTH
        self.height: int = VIRTUAL_HEIGHT
        self.is_open: bool = False
        self.freewrite_mode: bool = False
        self.exit_freewrite_modal: Optional[_ConfirmExitFreewriteModal] = None

        # Native 320x180 virtual surface for pixel-art CRT backgrounds
        self.surface = pygame.Surface((self.width, self.height))
        self.native_surface = self.surface

        # Native 320x180 tab backgrounds (CRT bezel and active tab underline baked in)
        self.tab_backgrounds: Dict[str, Optional[pygame.Surface]] = {
            "JOB_BOARD": self._load_asset("job_view.png"),
            "EDITOR": self._load_asset("editor_view.png"),
            "ACHIEVEMENTS": self._load_asset("community_view.png"),
        }

        self.active_tab: str = "JOB_BOARD"

        # Build views first so TerminalSession can wire catalogs into JobBoardView
        self.views: Dict[str, Any] = {}
        self.session = TerminalSession(
            event_bus=event_bus,
            save_manager=save_manager,
            views=self.views,
            on_switch_tab=self._set_active_tab,
        )

        self.views["JOB_BOARD"] = JobBoardView(
            event_bus, save_manager, self.session.project_catalog
        )
        self.views["EDITOR"] = EditorView(event_bus)
        self.views["ACHIEVEMENTS"] = AchievementsView(event_bus, save_manager)

        self.session.hydrate_from_save()
        self._register_overlay_subscriptions()

    # ==========================================================================
    # COMPATIBILITY PROPERTIES (DELEGATED TO TERMINAL SESSION)
    # ==========================================================================

    @property
    def project_catalog(self) -> Any:
        return self.session.project_catalog

    @property
    def special_job_catalog(self) -> Any:
        return self.session.special_job_catalog

    @property
    def judge(self) -> Any:
        return self.session.judge

    @property
    def file_io_manager(self) -> Any:
        return self.session.file_io_manager

    @property
    def modal(self) -> Any:
        return self.session.modal

    @modal.setter
    def modal(self, value: Any) -> None:
        self.session.modal = value

    @property
    def file_browser_modal(self) -> Any:
        return self.session.file_browser_modal

    @file_browser_modal.setter
    def file_browser_modal(self, value: Any) -> None:
        self.session.file_browser_modal = value

    @property
    def save_as_modal(self) -> Any:
        return self.session.save_as_modal

    @save_as_modal.setter
    def save_as_modal(self, value: Any) -> None:
        self.session.save_as_modal = value

    @property
    def confirm_abandon_modal(self) -> Any:
        return self.session.confirm_abandon_modal

    @confirm_abandon_modal.setter
    def confirm_abandon_modal(self, value: Any) -> None:
        self.session.confirm_abandon_modal = value

    @property
    def confirm_delete_modal(self) -> Any:
        return self.session.confirm_delete_modal

    @confirm_delete_modal.setter
    def confirm_delete_modal(self, value: Any) -> None:
        self.session.confirm_delete_modal = value

    # ==========================================================================
    # OVERLAY LIFECYCLE & WORLD TRIGGER SUBSCRIPTIONS
    # ==========================================================================

    def _register_overlay_subscriptions(self) -> None:
        """Listens for desk terminal interaction triggers from WorldEngine."""
        if not (self.event_bus and hasattr(self.event_bus, "subscribe")):
            return

        self.event_bus.subscribe(WorldActionTriggered, self._on_world_action)
        self.event_bus.subscribe("OPEN_TERMINAL", self._on_open_terminal)
        self.event_bus.subscribe("CLOSE_TERMINAL", self._on_close_terminal)

    def _on_world_action(self, event: WorldActionTriggered) -> None:
        """Opens TerminalOS when the player interacts with the desk computer."""
        if event.action.upper() == "OPEN_TERMINAL":
            self.open()

    def _on_open_terminal(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        self.open()

    def _on_close_terminal(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        self.close()

    def open(self) -> None:
        """Activates the CRT desktop overlay in normal story mode."""
        self.freewrite_mode = False
        self.exit_freewrite_modal = None
        self.is_open = True
        if self.overlay_manager is not None and hasattr(self.overlay_manager, "push"):
            self.overlay_manager.push(self, key="terminal")
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("TERMINAL_OPENED")

    def open_freewrite(self) -> None:
        """Launches TerminalOS directly into standalone Free-Writing mode."""
        self.freewrite_mode = True
        self.exit_freewrite_modal = None
        self.is_open = True
        self.active_tab = "EDITOR"

        editor = self.views.get("EDITOR")
        if editor is not None:
            if hasattr(editor, "set_active_contracts"):
                editor.set_active_contracts([])
            if hasattr(editor, "clear_special_contract"):
                editor.clear_special_contract()
            if hasattr(editor, "reset"):
                editor.reset(text="", contract=None)

        if self.overlay_manager is not None and hasattr(self.overlay_manager, "push"):
            self.overlay_manager.push(self, key="terminal")
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("TERMINAL_OPENED")

    def close(self) -> None:
        """Dismisses the CRT desktop overlay and returns to world or title screen."""
        was_freewrite = self.freewrite_mode
        self.is_open = False
        self.freewrite_mode = False
        self.exit_freewrite_modal = None

        if self.overlay_manager is not None and hasattr(self.overlay_manager, "remove"):
            self.overlay_manager.remove(self)
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("TERMINAL_CLOSED")
            if was_freewrite:
                self.event_bus.emit("RETURN_TO_TITLE")

    def _arm_freewrite_exit_modal(self) -> None:
        """Opens the 2-step ESC / Save confirmation modal in Freewrite mode."""
        if self.exit_freewrite_modal is not None:
            return
        editor = self.views.get("EDITOR")
        has_text = bool(editor and getattr(editor, "editor_text", "").strip())

        def _save_first() -> None:
            filename = (
                getattr(editor, "current_filename", "untitled_draft")
                if editor
                else "untitled_draft"
            )
            text = getattr(editor, "editor_text", "") if editor else ""
            if self.event_bus and hasattr(self.event_bus, "emit"):
                self.event_bus.emit(
                    "OPEN_SAVE_AS_DIALOG",
                    current_filename=filename,
                    text_content=text,
                    contract=None,
                    mode="SAVE",
                )

        def _clear_modal() -> None:
            self.exit_freewrite_modal = None

        self.exit_freewrite_modal = _ConfirmExitFreewriteModal(
            event_bus=self.event_bus,
            has_unsaved_text=has_text,
            on_save_and_exit=_save_first,
            on_exit_without_saving=self.close,
            on_dismiss=_clear_modal,
        )

    def _set_active_tab(self, tab_key: str) -> None:
        """Switches the active CRT terminal tab (locked to EDITOR in freewrite mode)."""
        if self.freewrite_mode:
            self.active_tab = "EDITOR"
            return
        if tab_key in self.views:
            self.active_tab = tab_key

    def _load_asset(self, filename: str) -> Optional[pygame.Surface]:
        """Locates and loads native 320x180 CRT background graphics."""
        meipass = getattr(sys, "_MEIPASS", None)
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )

        search_paths: List[str] = []
        if meipass:
            search_paths.extend(
                [
                    os.path.join(meipass, "assets", "ui", "overlays", filename),
                    os.path.join(meipass, "assets", "ui", "elements", filename),
                    os.path.join(meipass, "assets", "ui", filename),
                    os.path.join(meipass, "assets", filename),
                ]
            )

        search_paths.extend(
            [
                os.path.join(project_root, "assets", "ui", "overlays", filename),
                os.path.join(project_root, "assets", "ui", "elements", filename),
                os.path.join(project_root, "assets", "ui", filename),
                os.path.join(project_root, "assets", filename),
                os.path.join("assets", "ui", "overlays", filename),
                os.path.join("assets", "ui", filename),
            ]
        )

        for path in search_paths:
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path).convert_alpha()
                    if img.get_size() != (self.width, self.height):
                        return pygame.transform.scale(img, (self.width, self.height))
                    return img
                except Exception as exc:
                    print(f"[TerminalOS Warning] Could not load asset {path}: {exc}")
        return None

    # ==========================================================================
    # EVENT PROCESSING, UPDATE & SINGLE-PASS FRAME COMPOSITING
    # ==========================================================================

    def process_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> bool:
        """Routes input events to the top-most modal, tab bar, active view, or ESC."""
        # 1. Top-most active child modal intercepts all input first
        for active_modal in reversed(self.session.get_active_modals()):
            if hasattr(active_modal, "process_event"):
                return bool(active_modal.process_event(event, virtual_mouse_pos))

        # 2. Freewrite 2-step ESC / Save confirmation modal intercepts when armed
        if self.exit_freewrite_modal is not None:
            return bool(
                self.exit_freewrite_modal.process_event(event, virtual_mouse_pos)
            )

        # 3. Standalone Freewrite subtle bezel Title button hitbox
        if (
            self.freewrite_mode
            and event.type == pygame.MOUSEBUTTONDOWN
            and event.button == 1
        ):
            mx, my = virtual_mouse_pos
            if TITLE_BTN_RECT_VIRTUAL.collidepoint(mx, my):
                self._arm_freewrite_exit_modal()
                return True

        # 4. Tab Navigation Hitbox Testing (disabled in standalone Freewrite mode)
        if (
            not self.freewrite_mode
            and event.type == pygame.MOUSEBUTTONDOWN
            and event.button == 1
        ):
            mx, my = virtual_mouse_pos
            if TAB_BAR_Y_MIN <= my <= TAB_BAR_Y_MAX:
                for tab_key, min_x, max_x in TAB_REGIONS:
                    if min_x <= mx <= max_x:
                        self.active_tab = tab_key
                        return True

        # 5. Route to active tab view
        current_view = self.views.get(self.active_tab)
        if current_view and hasattr(current_view, "process_event"):
            if current_view.process_event(event, virtual_mouse_pos):
                return True

        # 6. First ESC press arms confirmation in Freewrite; closes directly in Story mode
        if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            if self.freewrite_mode:
                self._arm_freewrite_exit_modal()
            else:
                self.close()
            return True

        return True

    def update(self, dt: float) -> None:
        """Forwards frame delta-time ticks to the currently active terminal tab view."""
        current_view = self.views.get(self.active_tab)
        if current_view and hasattr(current_view, "update"):
            current_view.update(dt)

    def _draw_backdrop(self, frame: FrameContext) -> None:
        """Draws the 320x180 pixel-art CRT monitor bezel and active tab background."""
        active_bg = self.tab_backgrounds.get(self.active_tab)
        if active_bg is not None:
            self.surface.blit(active_bg, (0, 0))
        else:
            self.surface.fill((253, 251, 247))

        if frame.virtual_surface is not None and frame.virtual_surface is not self.surface:
            frame.virtual_surface.blit(self.surface, (0, 0))

        if not frame.high_res:
            if frame.target is not self.surface:
                frame.target.blit(self.surface, (0, 0))
            return

        scaled_w = max(1, frame.sw(self.width))
        scaled_h = max(1, frame.sh(self.height))
        scaled_bg = pygame.transform.scale(self.surface, (scaled_w, scaled_h))
        frame.target.blit(scaled_bg, frame.offset)

    def _draw_freewrite_title_pill(self, frame: FrameContext) -> None:
        """Draws a subtle, native CRT-bezel [ESC] Title pill in standalone Freewrite."""
        if not self.freewrite_mode or not frame.high_res:
            return

        ox, oy = frame.offset
        mx, my = frame.mouse_pos
        pill_rect = pygame.Rect(
            ox + frame.sw(TITLE_BTN_RECT_VIRTUAL.x),
            oy + frame.sh(TITLE_BTN_RECT_VIRTUAL.y),
            frame.sw(TITLE_BTN_RECT_VIRTUAL.width),
            frame.sh(TITLE_BTN_RECT_VIRTUAL.height),
        )

        hovered = TITLE_BTN_RECT_VIRTUAL.collidepoint(mx, my)
        bg_col = (28, 76, 38) if hovered else (18, 52, 25)
        border_col = (110, 190, 125) if hovered else (52, 120, 66)
        text_col = (224, 248, 228) if hovered else (178, 218, 184)

        pygame.draw.rect(frame.target, bg_col, pill_rect, border_radius=4)
        pygame.draw.rect(frame.target, border_col, pill_rect, width=1, border_radius=4)

        fonts = get_font_cache()
        font_pill = fonts.get("Segoe UI", 11, bold=True)
        lbl = font_pill.render("[ESC] Title", frame.antialias, text_col)
        frame.target.blit(
            lbl,
            (
                pill_rect.centerx - lbl.get_width() // 2,
                pill_rect.centery - lbl.get_height() // 2,
            ),
        )

    def draw(self, frame: FrameContext) -> None:
        """Renders the CRT backdrop, active tab view, and open modals in one pass."""
        self._draw_backdrop(frame)

        # Active tab view
        current_view = self.views.get(self.active_tab)
        if current_view is not None:
            if hasattr(current_view, "draw"):
                current_view.draw(frame)
            elif frame.high_res and hasattr(current_view, "render_high_res"):
                current_view.render_high_res(
                    frame.target, frame.mouse_pos, frame.scale, frame.offset
                )
            elif hasattr(current_view, "render"):
                current_view.render(frame.target, frame.mouse_pos)

        self._draw_freewrite_title_pill(frame)

        # Open child modals ordered bottom-to-top
        for active_modal in self.session.get_active_modals():
            if hasattr(active_modal, "draw"):
                active_modal.draw(frame)
            elif frame.high_res and hasattr(active_modal, "render_high_res"):
                active_modal.render_high_res(
                    frame.target, frame.mouse_pos, frame.scale, frame.offset
                )
            elif hasattr(active_modal, "render"):
                res = active_modal.render(frame.mouse_pos)
                if isinstance(res, pygame.Surface):
                    frame.target.blit(res, (0, 0))

        # Freewrite 2-step ESC / Save confirmation modal on top if armed
        if self.exit_freewrite_modal is not None:
            self.exit_freewrite_modal.draw(frame)

    # ==========================================================================
    # LEGACY DUAL-PASS COMPATIBILITY SHIMS
    # ==========================================================================

    def render(
        self,
        surface: Optional[pygame.Surface] = None,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        **kwargs: Any,
    ) -> pygame.Surface:
        """Legacy Pass 1 fallback shim for callers not yet using FrameContext."""
        target = surface if surface is not None else self.surface
        self.draw(FrameContext.for_fallback(target, virtual_mouse_pos))
        return target

    def render_high_res_overlay(
        self,
        screen_surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        """Legacy Pass 2 overlay shim for callers not yet using FrameContext."""
        sw, sh = screen_surface.get_size()
        scale = min(sw / self.width, sh / self.height)
        offset = (
            (sw - int(self.width * scale)) // 2,
            (sh - int(self.height * scale)) // 2,
        )
        self.draw(
            FrameContext.for_screen(
                screen_surface,
                virtual_mouse_pos=virtual_mouse_pos,
                scale=scale,
                offset=offset,
            )
        )