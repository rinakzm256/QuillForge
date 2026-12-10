"""Spectator debug HUD, spatial hitbox renderer, and cheat hotkey dispatcher.

Single Responsibility:
    Provides non-intrusive developer diagnostics—including an F3 telemetry/stats
    HUD, F2 world-space collision/trigger wireframes, F1/F4–F9 gameplay cheat
    shortcuts, and a clickable save-slot reset control—without mutating engine
    internals directly.

Architecture & Coupling:
    - Strictly observant: inspects ``WorldEngine`` and ``SaveManager`` defensively
      via ``getattr``/``hasattr`` so engine refactors cannot break debug rendering.
    - EventBus Subscriptions:
        * Global wildcard observer via ``event_bus.subscribe_all()`` to capture
          all system events into a rolling telemetry feed.
    - EventBus Emissions:
        * ``DEBUG_ADD_FUNDS`` (``amount=1000``) — triggered by ``F1``.
        * ``DEBUG_CLEAR_PORTFOLIO`` — triggered by ``F4``.
        * ``DEBUG_AUTOFILL_DRAFT`` (``quality="sub-par"|"average"|"great"``) —
          triggered by ``F5``, ``F6``, and ``F7``.
        * ``DEBUG_REROLL_JOBS`` — triggered by ``F8``.
        * ``DEBUG_RESET_SAVE_SLOT`` (``slot_name``) — triggered by ``F9`` or the
          clickable HUD reset button (with two-step confirmation).

Dependencies:
    - Standard library: ``os``, ``typing``
    - Third-party: ``pygame``
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Tuple

import pygame


# ==============================================================================
# MODULE HELPERS
# ==============================================================================


def _load_debug_font(size: int, bold: bool = False) -> pygame.font.Font:
    """Loads the project pixel TTF font if available, falling back cleanly to Consolas."""
    pygame.font.init()
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    font_paths = [
        os.path.join(base_dir, "assets", "fonts", "PressStart2P-Regular.ttf"),
        os.path.join(base_dir, "assets", "fonts", "PressStart2P.ttf"),
        os.path.join(base_dir, "assets", "fonts", "ready_player_2.ttf"),
        os.path.join(base_dir, "assets", "fonts", "pixel.ttf"),
    ]

    for path in font_paths:
        if os.path.exists(path):
            try:
                return pygame.font.Font(path, size)
            except Exception:
                pass

    sys_fonts = pygame.font.get_fonts()
    for font_name in ["pressstart2p", "readyplayer2", "consolas"]:
        if font_name in sys_fonts:
            return pygame.font.SysFont(font_name, size, bold=bold)

    return pygame.font.SysFont("Consolas", size, bold=bold)


# ==============================================================================
# DEBUG MANAGER SUBSYSTEM
# ==============================================================================


class DebugManager:
    """Strictly observant spectator debug subsystem.

    Passively inspects target modules (such as ``WorldEngine`` and ``SaveManager``)
    to render spatial hitboxes and telemetry overlays while routing cheat commands
    exclusively through ``EventBus``.
    """

    CONFIRM_TIMEOUT_MS = 4000
    FEEDBACK_TIMEOUT_MS = 1800

    # ==========================================================================
    # INITIALIZATION & EVENTBUS WIRING
    # ==========================================================================

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
    ) -> None:
        """Initializes debug state flags, fonts, color palette, and EventBus observer."""
        self.event_bus = event_bus
        self.save_manager = save_manager

        self.show_debug_hud: bool = False
        self.show_hitboxes: bool = False

        self.event_logs: List[str] = []
        self.max_log_entries: int = 6

        self.font_debug = _load_debug_font(9)
        self.font_header = _load_debug_font(9, bold=True)

        # HUD panel styling (RGBA background + high-contrast terminal accents)
        self.color_hud_bg = (15, 20, 26, 235)
        self.color_border = (0, 200, 140)
        self.color_text_title = (0, 255, 170)
        self.color_text_body = (180, 200, 220)
        self.color_text_log = (255, 215, 0)

        # Save-slot reset button styling
        self.color_btn_bg = (58, 22, 28)
        self.color_btn_hover = (88, 30, 38)
        self.color_btn_border = (235, 85, 95)
        self.color_btn_confirm_bg = (145, 32, 36)
        self.color_btn_confirm_border = (255, 220, 90)
        self.color_btn_text = (255, 230, 230)

        # World-space spatial wireframe color coding
        self.color_walkable_poly = (0, 255, 120)
        self.color_solid_rect = (255, 60, 60)
        self.color_trigger_rect = (0, 180, 255)
        self.color_player_hitbox = (255, 230, 0)

        # Interactive HUD button state
        self._reset_button_rect: Optional[pygame.Rect] = None
        self._is_reset_hovered: bool = False
        self._confirm_reset_until_ms: int = 0
        self._reset_feedback_until_ms: int = 0

        self._setup_event_logging()

    def _setup_event_logging(self) -> None:
        """Registers a wildcard listener on EventBus if ``subscribe_all`` is supported."""
        if self.event_bus and hasattr(self.event_bus, "subscribe_all"):
            self.event_bus.subscribe_all(self._log_telemetry_event)

    def _log_telemetry_event(
        self,
        event_name: str,
        payload: Optional[Dict[str, Any]] = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        """Formats and appends any EventBus signal to the rolling telemetry log."""
        merged_payload: Dict[str, Any] = {}
        if isinstance(payload, dict):
            merged_payload.update(payload)
        elif payload is not None:
            merged_payload["data"] = payload
        if args:
            merged_payload["args"] = args
        if kwargs:
            merged_payload.update(kwargs)

        payload_str = f" {merged_payload}" if merged_payload else ""
        log_entry = f"> [{event_name}]{payload_str}"
        self.event_logs.append(log_entry)
        if len(self.event_logs) > self.max_log_entries:
            self.event_logs.pop(0)

    def _get_active_slot_name(self) -> str:
        """Passively inspects ``save_manager`` for the active save slot identifier."""
        if self.save_manager:
            slot = getattr(self.save_manager, "slot_name", None)
            if isinstance(slot, str) and slot.strip():
                return slot.strip()
        return "save_slot_1"

    def _is_reset_armed(self, now_ms: Optional[int] = None) -> bool:
        """Returns ``True`` while awaiting the second confirmation click/keypress."""
        current = pygame.time.get_ticks() if now_ms is None else now_ms
        if self._confirm_reset_until_ms > current:
            return True
        self._confirm_reset_until_ms = 0
        return False

    def _trigger_reset_action(self) -> None:
        """Handles two-step confirmation and dispatches ``DEBUG_RESET_SAVE_SLOT``."""
        now_ms = pygame.time.get_ticks()
        slot_name = self._get_active_slot_name()

        if not self._is_reset_armed(now_ms):
            self._confirm_reset_until_ms = now_ms + self.CONFIRM_TIMEOUT_MS
            return

        self._confirm_reset_until_ms = 0
        self._reset_feedback_until_ms = now_ms + self.FEEDBACK_TIMEOUT_MS

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("DEBUG_RESET_SAVE_SLOT", slot_name=slot_name)
        else:
            if self.save_manager and hasattr(self.save_manager, "reset_current_slot"):
                self.save_manager.reset_current_slot()
            self._log_telemetry_event("DEBUG_RESET_SAVE_SLOT", slot_name=slot_name)

    # ==========================================================================
    # INPUT HANDLING (FUNCTION-KEY CHEATS, TOGGLES & HUD BUTTON)
    # ==========================================================================

    def process_event(self, event: pygame.event.Event) -> bool:
        """Processes F1–F9 developer hotkeys and F3 HUD button clicks.

        Args:
            event: Raw Pygame event in native display coordinates.

        Returns:
            ``True`` if the event interacted with the active Debug HUD button and
            should be consumed; ``False`` otherwise.
        """
        if self.show_debug_hud and self._reset_button_rect is not None:
            if event.type == pygame.MOUSEMOTION:
                self._is_reset_hovered = self._reset_button_rect.collidepoint(event.pos)
                return False
            if event.type == pygame.MOUSEBUTTONDOWN and getattr(event, "button", 0) == 1:
                if self._reset_button_rect.collidepoint(event.pos):
                    self._trigger_reset_action()
                    return True
                if self._is_reset_armed():
                    # Clicking outside the button disarms pending reset confirmation
                    self._confirm_reset_until_ms = 0

        if event.type != pygame.KEYDOWN:
            return False

        if event.key == pygame.K_F3:
            self.show_debug_hud = not self.show_debug_hud
            if not self.show_debug_hud:
                self._reset_button_rect = None
                self._is_reset_hovered = False
                self._confirm_reset_until_ms = 0
        elif event.key == pygame.K_F2:
            self.show_hitboxes = not self.show_hitboxes
        elif event.key == pygame.K_F1:
            if self.event_bus:
                self.event_bus.emit("DEBUG_ADD_FUNDS", amount=1000)
            else:
                self._log_telemetry_event("DEBUG_ADD_FUNDS", amount=1000)
        elif event.key == pygame.K_F4:
            if self.event_bus:
                self.event_bus.emit("DEBUG_CLEAR_PORTFOLIO")
            else:
                self._log_telemetry_event("DEBUG_CLEAR_PORTFOLIO")

        # Three-tier manuscript draft autofill cheats (F5 = Low, F6 = Mid, F7 = High)
        elif event.key == pygame.K_F5:
            if self.event_bus:
                self.event_bus.emit("DEBUG_AUTOFILL_DRAFT", quality="sub-par")
            else:
                self._log_telemetry_event("DEBUG_AUTOFILL_DRAFT", quality="sub-par")
        elif event.key == pygame.K_F6:
            if self.event_bus:
                self.event_bus.emit("DEBUG_AUTOFILL_DRAFT", quality="average")
            else:
                self._log_telemetry_event("DEBUG_AUTOFILL_DRAFT", quality="average")
        elif event.key == pygame.K_F7:
            if self.event_bus:
                self.event_bus.emit("DEBUG_AUTOFILL_DRAFT", quality="great")
            else:
                self._log_telemetry_event("DEBUG_AUTOFILL_DRAFT", quality="great")

        # Job board refresh cheat
        elif event.key == pygame.K_F8:
            if self.event_bus:
                self.event_bus.emit("DEBUG_REROLL_JOBS")
            else:
                self._log_telemetry_event("DEBUG_REROLL_JOBS")

        # Two-step active save slot reset shortcut
        elif event.key == pygame.K_F9:
            self.show_debug_hud = True
            self._trigger_reset_action()
            return True

        return False

    # ==========================================================================
    # RENDERING (WORLD HITBOXES & HUD OVERLAY)
    # ==========================================================================

    def render_world_debug(
        self,
        surface: pygame.Surface,
        world_engine: Optional[Any] = None,
        camera_offset: Optional[pygame.Vector2] = None,
    ) -> None:
        """Passively inspects ``world_engine`` and draws spatial hitboxes in world space."""
        if not self.show_hitboxes or not world_engine:
            return

        ox = int(camera_offset.x) if camera_offset else 0
        oy = int(camera_offset.y) if camera_offset else 0

        # 1. Walkable Polygons (Green Outlines)
        walkable_polygons = getattr(world_engine, "walkable_polygons", None)
        if walkable_polygons:
            for poly in walkable_polygons:
                pts = poly.get("points", [])
                if len(pts) >= 3:
                    screen_pts = [(int(px - ox), int(py - oy)) for px, py in pts]
                    pygame.draw.polygon(
                        surface, self.color_walkable_poly, screen_pts, width=1
                    )

        # 2. Solid Collision Rectangles (Red Outlines)
        solid_rects = getattr(world_engine, "solid_rects", None)
        if solid_rects:
            for r in solid_rects:
                offset_rect = r.move(-ox, -oy)
                pygame.draw.rect(
                    surface, self.color_solid_rect, offset_rect, width=1
                )

        # 3. Interaction Trigger Zones (Cyan Outlines)
        triggers = getattr(world_engine, "triggers", None)
        if triggers:
            for trg in triggers:
                r = trg.rect if hasattr(trg, "rect") else trg
                if isinstance(r, pygame.Rect):
                    offset_rect = r.move(-ox, -oy)
                    pygame.draw.rect(
                        surface, self.color_trigger_rect, offset_rect, width=1
                    )

        # 4. Player Feet Collider (Yellow Outline)
        player = getattr(world_engine, "player", None)
        if player and hasattr(player, "rect"):
            offset_rect = player.rect.move(-ox, -oy)
            pygame.draw.rect(
                surface, self.color_player_hitbox, offset_rect, width=1
            )

    def render_ui_overlay(
        self,
        surface: pygame.Surface,
        current_state: str = "WORLD",
        fps: float = 60.0,
    ) -> None:
        """Renders the semi-transparent F3 debug panel with stats, hotkeys, reset button, and logs."""
        if not self.show_debug_hud:
            self._reset_button_rect = None
            return

        panel_x, panel_y = 10, 10
        panel_w, panel_h = 340, 192
        panel_surf = pygame.Surface((panel_w, panel_h), pygame.SRCALPHA)
        panel_surf.fill(self.color_hud_bg)
        pygame.draw.rect(
            panel_surf,
            self.color_border,
            (0, 0, panel_w, panel_h),
            width=1,
            border_radius=4,
        )

        # Header & Active State
        header_txt = f"--- DEBUG MENU (F3) --- State: {current_state}"
        h_surf = self.font_header.render(header_txt, True, self.color_text_title)
        panel_surf.blit(h_surf, (8, 6))

        # Passive SaveManager slot & balance lookup
        slot_name = self._get_active_slot_name()
        balance = 0
        if self.save_manager:
            if hasattr(self.save_manager, "get_balance"):
                balance = self.save_manager.get_balance()
            elif hasattr(self.save_manager, "coins"):
                balance = self.save_manager.coins

        bal_txt = f"Slot: {slot_name} | Coins: {balance} | FPS: {int(fps)}"
        b_surf = self.font_debug.render(bal_txt, True, self.color_text_body)
        panel_surf.blit(b_surf, (8, 22))

        # Hotkey Legend
        k1 = self.font_debug.render(
            "[F2] Hitboxes | [F1] +1000 Coins | [F4] Clear Port", True, self.color_text_title
        )
        k2 = self.font_debug.render(
            "Autofill: [F5] Bad | [F6] Avg | [F7] Good", True, self.color_text_title
        )
        k3 = self.font_debug.render(
            "[F8] Reroll Jobs | [F9] Reset Save Slot", True, self.color_text_title
        )
        panel_surf.blit(k1, (8, 38))
        panel_surf.blit(k2, (8, 52))
        panel_surf.blit(k3, (8, 66))

        # Clickable Slot-Aware Save Reset Button
        now_ms = pygame.time.get_ticks()
        armed = self._is_reset_armed(now_ms)
        recently_cleared = self._reset_feedback_until_ms > now_ms

        local_btn_rect = pygame.Rect(8, 82, panel_w - 16, 22)
        self._reset_button_rect = pygame.Rect(
            panel_x + local_btn_rect.x,
            panel_y + local_btn_rect.y,
            local_btn_rect.width,
            local_btn_rect.height,
        )

        if armed:
            btn_bg = self.color_btn_confirm_bg
            btn_border = self.color_btn_confirm_border
            btn_label = f"CONFIRM RESET {slot_name.upper()}? (CLICK / F9)"
        elif recently_cleared:
            btn_bg = (24, 78, 52)
            btn_border = self.color_text_title
            btn_label = f"CLEARED {slot_name}!"
        else:
            btn_bg = (
                self.color_btn_hover if self._is_reset_hovered else self.color_btn_bg
            )
            btn_border = self.color_btn_border
            btn_label = f"RESET SAVE ({slot_name}) [F9]"

        pygame.draw.rect(panel_surf, btn_bg, local_btn_rect, border_radius=3)
        pygame.draw.rect(
            panel_surf, btn_border, local_btn_rect, width=1, border_radius=3
        )
        btn_surf = self.font_header.render(btn_label, True, self.color_btn_text)
        btn_text_pos: Tuple[int, int] = (
            local_btn_rect.centerx - btn_surf.get_width() // 2,
            local_btn_rect.centery - btn_surf.get_height() // 2,
        )
        panel_surf.blit(btn_surf, btn_text_pos)

        # Recent EventBus Telemetry Feed (last 4 entries)
        t_header = self.font_header.render(
            "--- EVENT TELEMETRY LOGS ---", True, self.color_text_title
        )
        panel_surf.blit(t_header, (8, 112))

        log_y = 126
        for log in self.event_logs[-4:]:
            l_surf = self.font_debug.render(log[:50], True, self.color_text_log)
            panel_surf.blit(l_surf, (8, log_y))
            log_y += 14

        surface.blit(panel_surf, (panel_x, panel_y))