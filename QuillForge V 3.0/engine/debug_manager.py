"""Developer debug overlay, spatial hitbox renderer, and cheat hotkey dispatcher.

Provides a non-intrusive spectator toolset (F3 telemetry HUD, F2 collision/trigger
wireframes, and F1/F4–F9 gameplay shortcuts) that inspects engine and state objects
passively while routing all state-mutating cheat commands through EventBus.
"""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
import os
from typing import Any, Dict, List, Optional, Tuple

import pygame

from engine.event_bus import EventBus


# ==============================================================================
# TYPED DEBUG COMMAND EVENTS
# ==============================================================================


@dataclass(frozen=True)
class DebugAddFunds:
    """Requests adding test currency to the active player wallet."""

    amount: int = 1000


@dataclass(frozen=True)
class DebugClearPortfolio:
    """Requests clearing all published works from the active save slot."""


@dataclass(frozen=True)
class DebugAutofillDraft:
    """Requests populating the active editor buffer with a sample manuscript."""

    quality: str = "great"


@dataclass(frozen=True)
class DebugRerollJobs:
    """Requests regenerating the available contracts on the job board."""


@dataclass(frozen=True)
class DebugResetSaveSlot:
    """Requests wiping progression data for the specified save slot."""

    slot_name: str


# ==============================================================================
# FONT LOADING HELPER
# ==============================================================================


def _load_debug_font(size: int, bold: bool = False) -> pygame.font.Font:
    """Loads the bundled pixel font if present, falling back to Consolas."""
    pygame.font.init()
    # Resolve project root from engine/debug_manager.py
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

    font_candidates = [
        os.path.join(project_root, "assets", "fonts", "PressStart2P-Regular.ttf"),
        os.path.join(project_root, "assets", "fonts", "PressStart2P.ttf"),
        os.path.join(project_root, "assets", "fonts", "ready_player_2.ttf"),
        os.path.join(project_root, "assets", "fonts", "pixel.ttf"),
    ]

    for path in font_candidates:
        if os.path.exists(path):
            try:
                return pygame.font.Font(path, size)
            except Exception:
                continue

    installed_fonts = pygame.font.get_fonts()
    for font_name in ("pressstart2p", "readyplayer2", "consolas"):
        if font_name in installed_fonts:
            return pygame.font.SysFont(font_name, size, bold=bold)

    return pygame.font.SysFont("Consolas", size, bold=bold)


# ==============================================================================
# DEBUG MANAGER
# ==============================================================================


class DebugManager:
    """Spectator debug overlay and event-driven cheat dispatcher.

    Inspects target objects defensively via ``getattr``/``hasattr`` so refactors
    in world or persistence modules cannot crash debug rendering.
    """

    CONFIRM_TIMEOUT_MS = 4000
    FEEDBACK_TIMEOUT_MS = 1800

    def __init__(
        self,
        event_bus: Optional[EventBus] = None,
        save_manager: Optional[Any] = None,
        game_state: Optional[Any] = None,
    ) -> None:
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.game_state = game_state

        self.show_debug_hud: bool = False
        self.show_hitboxes: bool = False

        self.event_logs: List[str] = []
        self.max_log_entries: int = 6

        self.font_debug = _load_debug_font(9)
        self.font_header = _load_debug_font(9, bold=True)

        # HUD panel palette
        self.color_hud_bg = (15, 20, 26, 235)
        self.color_border = (0, 200, 140)
        self.color_text_title = (0, 255, 170)
        self.color_text_body = (180, 200, 220)
        self.color_text_log = (255, 215, 0)

        # Save-slot reset button palette
        self.color_btn_bg = (58, 22, 28)
        self.color_btn_hover = (88, 30, 38)
        self.color_btn_border = (235, 85, 95)
        self.color_btn_confirm_bg = (145, 32, 36)
        self.color_btn_confirm_border = (255, 220, 90)
        self.color_btn_text = (255, 230, 230)

        # World-space wireframe colors
        self.color_walkable_poly = (0, 255, 120)
        self.color_solid_rect = (255, 60, 60)
        self.color_trigger_rect = (0, 180, 255)
        self.color_player_hitbox = (255, 230, 0)

        # Interactive reset button state
        self._reset_button_rect: Optional[pygame.Rect] = None
        self._is_reset_hovered: bool = False
        self._confirm_reset_until_ms: int = 0
        self._reset_feedback_until_ms: int = 0

        if self.event_bus is not None:
            self.event_bus.subscribe_all(self._on_event_observed)

    def _on_event_observed(self, event: Any) -> None:
        """Formats any EventBus message into a concise line for the HUD telemetry log."""
        if is_dataclass(event) and not isinstance(event, type):
            event_name = type(event).__name__
            payload: Dict[str, Any] = {
                f.name: getattr(event, f.name) for f in fields(event)
            }
            payload_str = f" {payload}" if payload else ""
            entry = f"> [{event_name}]{payload_str}"

        elif isinstance(event, str):
            entry = f"> [{event}]"
        else:
            entry = f"> [{type(event).__name__}] {event}"

        self.event_logs.append(entry)
        if len(self.event_logs) > self.max_log_entries:
            self.event_logs.pop(0)

    def _emit_or_log(self, event: Any) -> None:
        """Dispatches a debug command via EventBus, or logs locally if standalone."""
        if self.event_bus is not None:
            self.event_bus.emit(event)
        else:
            self._on_event_observed(event)

    def _get_active_slot_name(self) -> str:
        """Reads the active save slot identifier from GameState or SaveManager."""
        for source in (self.game_state, self.save_manager):
            if source is not None:
                slot = getattr(source, "slot_name", None)
                if isinstance(slot, str) and slot.strip():
                    return slot.strip()
        return "save_slot_1"

    def _get_current_balance(self) -> int:
        """Reads the player's current coin balance from GameState or SaveManager."""
        if self.game_state is not None:
            coins = getattr(self.game_state, "coins", None)
            if isinstance(coins, int):
                return coins

        if self.save_manager is not None:
            if hasattr(self.save_manager, "get_balance"):
                return int(self.save_manager.get_balance())
            coins = getattr(self.save_manager, "coins", None)
            if isinstance(coins, int):
                return coins

        return 0

    def _is_reset_armed(self, now_ms: Optional[int] = None) -> bool:
        """Returns True while waiting for the second click/keypress to confirm reset."""
        current = pygame.time.get_ticks() if now_ms is None else now_ms
        if self._confirm_reset_until_ms > current:
            return True
        self._confirm_reset_until_ms = 0
        return False

    def _trigger_reset_action(self) -> None:
        """Handles two-step confirmation before emitting DebugResetSaveSlot."""
        now_ms = pygame.time.get_ticks()
        slot_name = self._get_active_slot_name()

        if not self._is_reset_armed(now_ms):
            self._confirm_reset_until_ms = now_ms + self.CONFIRM_TIMEOUT_MS
            return

        self._confirm_reset_until_ms = 0
        self._reset_feedback_until_ms = now_ms + self.FEEDBACK_TIMEOUT_MS

        if self.event_bus is not None:
            self.event_bus.emit(DebugResetSaveSlot(slot_name=slot_name))
        else:
            if self.save_manager is not None and hasattr(self.save_manager, "reset_current_slot"):
                self.save_manager.reset_current_slot()
            self._on_event_observed(DebugResetSaveSlot(slot_name=slot_name))

    def process_event(self, event: pygame.event.Event) -> bool:
        """Handles F1–F9 debug hotkeys and clicks on the HUD reset button.

        Returns True when a mouse click interacts with the active HUD button so the
        main loop can consume the event instead of clicking through to the scene.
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
            self._emit_or_log(DebugAddFunds(amount=1000))
        elif event.key == pygame.K_F4:
            self._emit_or_log(DebugClearPortfolio())
        elif event.key == pygame.K_F5:
            self._emit_or_log(DebugAutofillDraft(quality="sub-par"))
        elif event.key == pygame.K_F6:
            self._emit_or_log(DebugAutofillDraft(quality="average"))
        elif event.key == pygame.K_F7:
            self._emit_or_log(DebugAutofillDraft(quality="great"))
        elif event.key == pygame.K_F8:
            self._emit_or_log(DebugRerollJobs())
        elif event.key == pygame.K_F9:
            self.show_debug_hud = True
            self._trigger_reset_action()
            return True

        return False

    def render_world_debug(
        self,
        surface: pygame.Surface,
        world_engine: Optional[Any] = None,
        camera_offset: Optional[pygame.Vector2] = None,
    ) -> None:
        """Draws walkable polygons, solid colliders, triggers, and player hitboxes."""
        if not self.show_hitboxes or world_engine is None:
            return

        ox = int(camera_offset.x) if camera_offset is not None else 0
        oy = int(camera_offset.y) if camera_offset is not None else 0

        walkable_polygons = getattr(world_engine, "walkable_polygons", None)
        if walkable_polygons:
            for poly in walkable_polygons:
                pts = poly.get("points", [])
                if len(pts) >= 3:
                    screen_pts = [(int(px - ox), int(py - oy)) for px, py in pts]
                    pygame.draw.polygon(surface, self.color_walkable_poly, screen_pts, width=1)

        solid_rects = getattr(world_engine, "solid_rects", None)
        if solid_rects:
            for rect in solid_rects:
                pygame.draw.rect(surface, self.color_solid_rect, rect.move(-ox, -oy), width=1)

        triggers = getattr(world_engine, "triggers", None)
        if triggers:
            for trigger in triggers:
                rect = trigger.rect if hasattr(trigger, "rect") else trigger
                if isinstance(rect, pygame.Rect):
                    pygame.draw.rect(surface, self.color_trigger_rect, rect.move(-ox, -oy), width=1)

        player = getattr(world_engine, "player", None)
        if player is not None and hasattr(player, "rect"):
            pygame.draw.rect(surface, self.color_player_hitbox, player.rect.move(-ox, -oy), width=1)

    def render_ui_overlay(
        self,
        surface: pygame.Surface,
        current_state: str = "WORLD",
        fps: float = 60.0,
    ) -> None:
        """Renders the F3 telemetry panel, hotkey legend, reset button, and event feed."""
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

        header_surf = self.font_header.render(
            f"--- DEBUG MENU (F3) --- State: {current_state}",
            True,
            self.color_text_title,
        )
        panel_surf.blit(header_surf, (8, 6))

        slot_name = self._get_active_slot_name()
        balance = self._get_current_balance()
        stats_surf = self.font_debug.render(
            f"Slot: {slot_name} | Coins: {balance} | FPS: {int(fps)}",
            True,
            self.color_text_body,
        )
        panel_surf.blit(stats_surf, (8, 22))

        hotkey_lines = (
            "[F2] Hitboxes | [F1] +1000 Coins | [F4] Clear Port",
            "Autofill: [F5] Bad | [F6] Avg | [F7] Good",
            "[F8] Reroll Jobs | [F9] Reset Save Slot",
        )
        for index, line in enumerate(hotkey_lines):
            line_surf = self.font_debug.render(line, True, self.color_text_title)
            panel_surf.blit(line_surf, (8, 38 + index * 14))

        # Clickable save-slot reset control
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
            btn_bg = self.color_btn_hover if self._is_reset_hovered else self.color_btn_bg
            btn_border = self.color_btn_border
            btn_label = f"RESET SAVE ({slot_name}) [F9]"

        pygame.draw.rect(panel_surf, btn_bg, local_btn_rect, border_radius=3)
        pygame.draw.rect(panel_surf, btn_border, local_btn_rect, width=1, border_radius=3)
        btn_surf = self.font_header.render(btn_label, True, self.color_btn_text)
        panel_surf.blit(
            btn_surf,
            (
                local_btn_rect.centerx - btn_surf.get_width() // 2,
                local_btn_rect.centery - btn_surf.get_height() // 2,
            ),
        )

        feed_header = self.font_header.render(
            "--- EVENT TELEMETRY LOGS ---", True, self.color_text_title
        )
        panel_surf.blit(feed_header, (8, 112))

        for index, entry in enumerate(self.event_logs[-4:]):
            log_surf = self.font_debug.render(entry[:50], True, self.color_text_log)
            panel_surf.blit(log_surf, (8, 126 + index * 14))

        surface.blit(panel_surf, (panel_x, panel_y))