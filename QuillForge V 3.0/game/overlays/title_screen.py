"""Title screen and 3-slot retro save selector overlay for QuillForge 3.0."""

from __future__ import annotations

import json
import math
import os
import random
from typing import Any, Dict, List, Optional, Tuple

import pygame

from domain.persistence import SaveManager
from ui_core.font_cache import fit_text, get_font_cache, wrap_text
from ui_core.frame_context import VIRTUAL_HEIGHT, VIRTUAL_WIDTH, FrameContext

__all__ = ["TitleScreenView", "OVERLAY_KEY"]

OVERLAY_KEY = "title_screen"

# Parchment & Ink Palette (matching BookshelfView)
COLOR_BG_BACKDROP = (22, 16, 13)
COLOR_WOOD_PLANK = (28, 20, 16)
COLOR_WOOD_SEAM = (16, 11, 9)
COLOR_FOLIO_OUTER = (64, 42, 28)
COLOR_FOLIO_BORDER = (168, 128, 84)
COLOR_GOLD_ACCENT = (205, 162, 96)
COLOR_PARCHMENT = (242, 233, 214)
COLOR_PARCHMENT_INNER = (233, 222, 197)
COLOR_INK_DARK = (40, 32, 24)
COLOR_INK_BODY = (50, 45, 40)
COLOR_INK_MUTED = (95, 85, 75)
COLOR_INK_FAINT = (130, 120, 110)
COLOR_RULE = (180, 170, 150)

COLOR_BTN_IDLE_FILL = (228, 217, 194)
COLOR_BTN_IDLE_BORDER = (150, 130, 100)
COLOR_BTN_HOVER_FILL = (212, 198, 170)
COLOR_BTN_HOVER_BORDER = (120, 92, 62)
COLOR_BTN_PRIMARY_FILL = (48, 35, 26)
COLOR_BTN_PRIMARY_HOVER = (72, 52, 38)
COLOR_BTN_PRIMARY_TEXT = (245, 224, 182)
COLOR_BTN_DANGER_FILL = (155, 48, 42)
COLOR_BTN_DANGER_HOVER = (188, 58, 50)

COLOR_BADGE_BG = (30, 22, 18)
COLOR_BADGE_BORDER = (160, 120, 80)
COLOR_BADGE_TEXT = (240, 210, 160)
COLOR_PAYOUT = (38, 120, 42)
COLOR_STREAK = (165, 95, 12)


class TitleScreenView:
    """High-resolution landing menu with New Game, 3-slot File Select, Freewrite, and Writer Tips."""

    TIP_AUTO_ADVANCE_SECONDS: float = 12.0

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        overlay_manager: Optional[Any] = None,
    ) -> None:
        self.event_bus = event_bus
        self.overlay_manager = overlay_manager

        self.is_open: bool = True
        # Modes: "MAIN" | "NEW_GAME_SLOTS" | "LOAD_GAME_SLOTS" | "CONFIRM_OVERWRITE"
        self.mode: str = "MAIN"
        self.selected_index: int = 0
        self.pending_overwrite_slot: Optional[str] = None
        self.slots_cache: List[Dict[str, Any]] = []

        # Data-driven beginner tips loaded from data/writer_tips.json
        self.writer_tips: List[Dict[str, str]] = self._load_writer_tips()
        self.tip_index: int = (
            random.randrange(len(self.writer_tips)) if self.writer_tips else 0
        )
        self.tip_timer: float = 0.0

        # Ambient backdrop animation state (lamp glow + drifting dust motes)
        self._anim_time: float = 0.0
        self._dust_motes: List[Dict[str, float]] = [
            {
                "x": random.uniform(0.04, 0.96),
                "y": random.uniform(0.05, 0.95),
                "vx": random.uniform(-0.006, 0.008),
                "vy": random.uniform(-0.012, -0.004),
                "r": random.uniform(1.2, 2.8),
                "phase": random.uniform(0.0, math.tau),
            }
            for _ in range(28)
        ]
        self._backdrop_cache: Optional[Tuple[Tuple[int, int], pygame.Surface]] = None

        # Optional decorative background sprite
        self.bg_img_raw: Optional[pygame.Surface] = None
        self.img_load_failed: bool = False
        self._scaled_bg_cache: Optional[Tuple[Tuple[int, int], pygame.Surface]] = None

        # Cached frame projection state
        self._last_surface_size: Tuple[int, int] = (1280, 720)
        self._last_scale: float = 1.0
        self._last_offset: Tuple[int, int] = (0, 0)

        # Typography via FontCache
        pygame.font.init()
        fonts = get_font_cache()
        self.font_logo = fonts.get("Georgia", 42, bold=True)
        self.font_tagline = fonts.get("Georgia", 15, italic=True)
        self.font_header = fonts.get("Trebuchet MS", 20, bold=True)
        self.font_title = fonts.get("Trebuchet MS", 16, bold=True)
        self.font_body = fonts.get("Segoe UI", 14, bold=True)
        self.font_tip = fonts.get("Segoe UI", 13)
        self.font_small = fonts.get("Segoe UI", 12)
        self.font_badge = fonts.get("Trebuchet MS", 16, bold=True)
        self.font_pill = fonts.get("Trebuchet MS", 11, bold=True)

        self.refresh_slots()

    # ------------------------------------------------------------------
    # Data-Driven Beginner Tips (data/writer_tips.json)
    # ------------------------------------------------------------------

    @staticmethod
    def _load_writer_tips() -> List[Dict[str, str]]:
        """Loads beginner writing and craft tips from ``data/writer_tips.json``."""
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        candidates = [
            os.path.join(project_root, "data", "writer_tips.json"),
            os.path.join("data", "writer_tips.json"),
        ]
        for path in candidates:
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as handle:
                    payload = json.load(handle)
                raw_tips = payload.get("tips", payload) if isinstance(payload, dict) else payload
                if isinstance(raw_tips, list):
                    cleaned: List[Dict[str, str]] = []
                    for item in raw_tips:
                        if isinstance(item, dict) and item.get("body"):
                            cleaned.append(
                                {
                                    "category": str(item.get("category", "TIP")).upper(),
                                    "title": str(item.get("title", "Writer's Note")),
                                    "body": str(item.get("body", "")),
                                }
                            )
                    if cleaned:
                        return cleaned
        return []

    def next_tip(self) -> None:
        """Advances to the next tip in ``writer_tips.json`` and resets the timer."""
        if self.writer_tips:
            self.tip_index = (self.tip_index + 1) % len(self.writer_tips)
        self.tip_timer = 0.0

    # ------------------------------------------------------------------
    # Lifecycle & Slot Discovery
    # ------------------------------------------------------------------

    def open(self, mode: str = "MAIN") -> None:
        """Opens the title screen overlay and refreshes 3-slot save metadata."""
        self.is_open = True
        self.mode = mode
        self.selected_index = 0
        self.pending_overwrite_slot = None
        self.tip_timer = 0.0
        self.refresh_slots()

        if self.overlay_manager is not None and hasattr(self.overlay_manager, "push"):
            self.overlay_manager.push(self, key=OVERLAY_KEY)

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("TITLE_SCREEN_OPENED")

    def close(self) -> None:
        """Closes the title screen overlay."""
        if not self.is_open:
            return
        self.is_open = False
        self.pending_overwrite_slot = None

        if self.overlay_manager is not None and hasattr(self.overlay_manager, "remove"):
            self.overlay_manager.remove(self)

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("TITLE_SCREEN_CLOSED")

    def refresh_slots(self) -> None:
        """Reads metadata for the 3 canonical retro save slots."""
        raw_slots = SaveManager.get_available_slots()
        by_name = {s["slot_name"]: s for s in raw_slots if isinstance(s, dict)}
        ordered: List[Dict[str, Any]] = []
        for slot_name in SaveManager.ALLOWED_SLOTS:
            entry = by_name.get(slot_name)
            if entry is not None:
                ordered.append(entry)
            else:
                ordered.append(
                    {
                        "slot_name": slot_name,
                        "exists": False,
                        "coins": 0,
                        "level": 1,
                        "exp": 0,
                        "publish_streak": 0,
                        "active_contracts_count": 0,
                    }
                )
        self.slots_cache = ordered

    def update(self, dt: float) -> None:
        """Advances ambient desk motes and rotates beginner tips on the main menu."""
        if not self.is_open:
            return

        step = max(0.0, min(0.1, float(dt or 0.016)))
        self._anim_time += step

        for mote in self._dust_motes:
            mote["x"] = (mote["x"] + mote["vx"] * step) % 1.0
            mote["y"] += mote["vy"] * step
            if mote["y"] < 0.02:
                mote["y"] = 0.98
                mote["x"] = random.uniform(0.04, 0.96)

        if self.mode == "MAIN" and len(self.writer_tips) > 1:
            self.tip_timer += step
            if self.tip_timer >= self.TIP_AUTO_ADVANCE_SECONDS:
                self.next_tip()

    # ------------------------------------------------------------------
    # Assets & Responsive Layout
    # ------------------------------------------------------------------

    def _load_background(self) -> None:
        """Attempts to load an optional title background if present in assets/ui."""
        if self.bg_img_raw is None and not self.img_load_failed:
            candidates = [
                os.path.join("assets", "ui", "overlays", "title_bg.png"),
                os.path.join("assets", "ui", "title_bg.png"),
            ]
            for path in candidates:
                if os.path.exists(path):
                    try:
                        self.bg_img_raw = pygame.image.load(path).convert_alpha()
                        return
                    except Exception:
                        pass
            self.img_load_failed = True

    def _get_procedural_backdrop(self, surface_size: Tuple[int, int]) -> pygame.Surface:
        """Builds a warm candlelit study desk backdrop with woodgrain & radial vignette."""
        if self._backdrop_cache is not None and self._backdrop_cache[0] == surface_size:
            return self._backdrop_cache[1]

        sw, sh = surface_size
        bg = pygame.Surface(surface_size)
        bg.fill(COLOR_BG_BACKDROP)

        # Horizontal walnut desk planks
        plank_h = max(36, sh // 14)
        for idx, y in enumerate(range(0, sh, plank_h)):
            shade = COLOR_WOOD_PLANK if idx % 2 == 0 else (25, 18, 14)
            pygame.draw.rect(bg, shade, pygame.Rect(0, y, sw, plank_h))
            pygame.draw.line(bg, COLOR_WOOD_SEAM, (0, y), (sw, y), 1)

        # Warm amber lamp glow behind the central folio
        glow_surf = pygame.Surface(surface_size, pygame.SRCALPHA)
        cx, cy = sw // 2, sh // 2
        max_r = int(max(sw, sh) * 0.56)
        steps = 26
        for i in range(steps, 0, -1):
            frac = i / float(steps)
            radius = int(max_r * frac)
            alpha = int((1.0 - frac) ** 1.7 * 72)
            pygame.draw.circle(glow_surf, (215, 148, 72, alpha), (cx, cy), radius)
        bg.blit(glow_surf, (0, 0))

        # Subtle outer vignette border
        vignette = pygame.Surface(surface_size, pygame.SRCALPHA)
        for border_idx in range(18):
            alpha = int((18 - border_idx) * 5.5)
            inset = border_idx * 10
            rect = pygame.Rect(inset, inset, max(1, sw - inset * 2), max(1, sh - inset * 2))
            pygame.draw.rect(vignette, (8, 5, 4, alpha), rect, width=10)
        bg.blit(vignette, (0, 0))

        self._backdrop_cache = (surface_size, bg)
        return bg

    def _get_panel_rect(self, surface_size: Tuple[int, int]) -> pygame.Rect:
        """Calculates centered parchment folio panel geometry."""
        sw, sh = surface_size
        panel_w = min(720, max(460, int(sw * 0.56)))
        panel_h = min(615, max(460, int(sh * 0.85)))
        px = (sw - panel_w) // 2
        py = (sh - panel_h) // 2
        return pygame.Rect(px, py, panel_w, panel_h)

    def _get_main_buttons(self, panel: pygame.Rect) -> List[Tuple[str, str, str, pygame.Rect]]:
        """Returns (action_key, title, subtitle, rect) for the 3 primary landing actions."""
        btn_w = panel.width - 112
        btn_h = 58
        start_x = panel.x + 56
        start_y = panel.y + 150
        gap = 12

        specs = [
            (
                "NEW_GAME",
                "New Game",
                "Begin a fresh writing career in one of 3 save slots",
            ),
            (
                "FILE_SELECT",
                "File Select",
                "Continue an existing story save from slots 1–3",
            ),
            (
                "FREEWRITE",
                "Freewrite",
                "Open the CRT word processor directly with no contracts",
            ),
        ]

        buttons: List[Tuple[str, str, str, pygame.Rect]] = []
        for idx, (key, label, sub) in enumerate(specs):
            rect = pygame.Rect(start_x, start_y + idx * (btn_h + gap), btn_w, btn_h)
            buttons.append((key, label, sub, rect))
        return buttons

    def _get_tip_card_rect(self, panel: pygame.Rect) -> pygame.Rect:
        """Returns the rectangle for the Writer's Desk Tip card below the 3 buttons."""
        card_w = panel.width - 112
        card_x = panel.x + 56
        card_y = panel.y + 364
        card_h = max(84, panel.bottom - 48 - card_y)
        return pygame.Rect(card_x, card_y, card_w, card_h)

    def _get_slot_rects(self, panel: pygame.Rect) -> Tuple[List[pygame.Rect], pygame.Rect]:
        """Returns the 3 save slot card rectangles and the Back button rectangle."""
        card_w = panel.width - 96
        card_h = 82
        start_x = panel.x + 48
        start_y = panel.y + 156
        gap = 16

        slot_rects = [
            pygame.Rect(start_x, start_y + i * (card_h + gap), card_w, card_h)
            for i in range(3)
        ]
        back_rect = pygame.Rect(panel.x + 48, panel.bottom - 66, 128, 36)
        return slot_rects, back_rect

    def _get_confirm_rects(self, panel: pygame.Rect) -> Tuple[pygame.Rect, pygame.Rect]:
        """Returns (confirm_overwrite_rect, cancel_rect) for overwrite dialog."""
        btn_w = 186
        btn_h = 44
        cy = panel.y + 320
        confirm_rect = pygame.Rect(panel.centerx - btn_w - 14, cy, btn_w, btn_h)
        cancel_rect = pygame.Rect(panel.centerx + 14, cy, btn_w, btn_h)
        return confirm_rect, cancel_rect

    def _resolve_screen_mouse(
        self,
        mouse_pos: Tuple[int, int],
        surface_size: Tuple[int, int],
        event: Optional[pygame.event.Event] = None,
    ) -> Tuple[int, int]:
        """Normalizes pointer coordinates to native screen pixels."""
        if event is not None and hasattr(event, "pos"):
            return int(event.pos[0]), int(event.pos[1])

        mx, my = int(mouse_pos[0]), int(mouse_pos[1])
        sw, _ = surface_size
        if (
            sw > VIRTUAL_WIDTH
            and self._last_scale > 1.0
            and 0 <= mx <= VIRTUAL_WIDTH
            and 0 <= my <= VIRTUAL_HEIGHT
        ):
            ox, oy = self._last_offset
            return (
                int(round(ox + mx * self._last_scale)),
                int(round(oy + my * self._last_scale)),
            )
        return mx, my

    # ------------------------------------------------------------------
    # Navigation Actions
    # ------------------------------------------------------------------

    def _trigger_main_action(self, action_key: str) -> None:
        if action_key == "NEW_GAME":
            self.refresh_slots()
            self.mode = "NEW_GAME_SLOTS"
            self.selected_index = 0
        elif action_key == "FILE_SELECT":
            self.refresh_slots()
            self.mode = "LOAD_GAME_SLOTS"
            self.selected_index = 0
        elif action_key == "FREEWRITE":
            self.close()
            if self.event_bus and hasattr(self.event_bus, "emit"):
                self.event_bus.emit("START_FREEWRITE")

    def _handle_slot_chosen(self, slot_index: int) -> None:
        if not (0 <= slot_index < len(self.slots_cache)):
            return
        slot_info = self.slots_cache[slot_index]
        slot_name = str(slot_info["slot_name"])
        exists = bool(slot_info.get("exists", False))
        has_progress = exists and (
            int(slot_info.get("coins", 0)) > 0
            or int(slot_info.get("level", 1)) > 1
            or int(slot_info.get("exp", 0)) > 0
            or int(slot_info.get("active_contracts_count", 0)) > 0
        )

        if self.mode == "NEW_GAME_SLOTS":
            if has_progress:
                self.pending_overwrite_slot = slot_name
                self.mode = "CONFIRM_OVERWRITE"
                self.selected_index = 1  # Default safely to Cancel
            else:
                self._launch_new_game(slot_name)
        elif self.mode == "LOAD_GAME_SLOTS":
            self._launch_load_game(slot_name)

    def _launch_new_game(self, slot_name: str) -> None:
        self.close()
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("START_NEW_GAME", slot_name=slot_name)

    def _launch_load_game(self, slot_name: str) -> None:
        self.close()
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("LOAD_SAVE_SLOT", slot_name=slot_name)

    # ------------------------------------------------------------------
    # Input Processing
    # ------------------------------------------------------------------

    def process_event(
        self,
        event: pygame.event.Event,
        mouse_pos: Tuple[int, int] = (0, 0),
        surface: Optional[pygame.Surface] = None,
    ) -> bool:
        """Consumes input while TitleScreenView is open."""
        if not self.is_open:
            return False

        target_surf = surface if surface is not None else pygame.display.get_surface()
        surf_size = (
            target_surf.get_size()
            if target_surf is not None
            else self._last_surface_size
        )
        mx, my = self._resolve_screen_mouse(mouse_pos, surf_size, event=event)
        panel = self._get_panel_rect(surf_size)

        if event.type == pygame.KEYDOWN:
            if self.mode == "MAIN":
                if event.key == pygame.K_TAB:
                    self.next_tip()
                    return True
                if event.key in (pygame.K_UP, pygame.K_w):
                    self.selected_index = (self.selected_index - 1) % 3
                    return True
                if event.key in (pygame.K_DOWN, pygame.K_s):
                    self.selected_index = (self.selected_index + 1) % 3
                    return True
                if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    keys = ("NEW_GAME", "FILE_SELECT", "FREEWRITE")
                    self._trigger_main_action(keys[self.selected_index])
                    return True

            elif self.mode in ("NEW_GAME_SLOTS", "LOAD_GAME_SLOTS"):
                if event.key == pygame.K_ESCAPE:
                    prev_mode = self.mode
                    self.mode = "MAIN"
                    self.selected_index = 0 if prev_mode == "NEW_GAME_SLOTS" else 1
                    return True
                if event.key in (pygame.K_UP, pygame.K_w):
                    self.selected_index = (self.selected_index - 1) % 3
                    return True
                if event.key in (pygame.K_DOWN, pygame.K_s):
                    self.selected_index = (self.selected_index + 1) % 3
                    return True
                if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    self._handle_slot_chosen(self.selected_index)
                    return True

            elif self.mode == "CONFIRM_OVERWRITE":
                if event.key == pygame.K_ESCAPE:
                    self.pending_overwrite_slot = None
                    self.mode = "NEW_GAME_SLOTS"
                    return True
                if event.key in (pygame.K_LEFT, pygame.K_RIGHT, pygame.K_a, pygame.K_d):
                    self.selected_index = 1 - self.selected_index
                    return True
                if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                    if self.selected_index == 0 and self.pending_overwrite_slot:
                        self._launch_new_game(self.pending_overwrite_slot)
                    else:
                        self.pending_overwrite_slot = None
                        self.mode = "NEW_GAME_SLOTS"
                    return True

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.mode == "MAIN":
                for idx, (action_key, _, _, rect) in enumerate(
                    self._get_main_buttons(panel)
                ):
                    if rect.collidepoint(mx, my):
                        self.selected_index = idx
                        self._trigger_main_action(action_key)
                        return True

                tip_rect = self._get_tip_card_rect(panel)
                if tip_rect.collidepoint(mx, my):
                    self.next_tip()
                    return True

            elif self.mode in ("NEW_GAME_SLOTS", "LOAD_GAME_SLOTS"):
                slot_rects, back_rect = self._get_slot_rects(panel)
                if back_rect.collidepoint(mx, my):
                    self.mode = "MAIN"
                    self.selected_index = 0
                    return True
                for idx, rect in enumerate(slot_rects):
                    if rect.collidepoint(mx, my):
                        self.selected_index = idx
                        self._handle_slot_chosen(idx)
                        return True

            elif self.mode == "CONFIRM_OVERWRITE":
                confirm_rect, cancel_rect = self._get_confirm_rects(panel)
                if confirm_rect.collidepoint(mx, my) and self.pending_overwrite_slot:
                    self._launch_new_game(self.pending_overwrite_slot)
                    return True
                if cancel_rect.collidepoint(mx, my):
                    self.pending_overwrite_slot = None
                    self.mode = "NEW_GAME_SLOTS"
                    return True

        return True

    # ------------------------------------------------------------------
    # Rendering (FrameContext + Direct Render)
    # ------------------------------------------------------------------

    def draw(self, frame: FrameContext) -> None:
        """Single-pass FrameContext draw hook invoked by OverlayManager."""
        if not self.is_open:
            return

        target = getattr(frame, "target", None) or pygame.display.get_surface()
        if target is None:
            return

        self._last_surface_size = target.get_size()
        self._last_scale = float(getattr(frame, "scale", 1.0) or 1.0)
        raw_offset = getattr(frame, "offset", (0, 0)) or (0, 0)
        self._last_offset = (int(raw_offset[0]), int(raw_offset[1]))

        screen_mouse = getattr(frame, "screen_mouse_pos", None)
        if screen_mouse is None:
            raw_mouse = getattr(frame, "mouse_pos", pygame.mouse.get_pos())
            screen_mouse = self._resolve_screen_mouse(raw_mouse, self._last_surface_size)

        self.render(target, screen_mouse)

    def render(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        """Renders the candlelit desk backdrop, ornate folio, and active menu view."""
        if not self.is_open:
            return

        surf_size = surface.get_size()
        self._last_surface_size = surf_size
        mx, my = self._resolve_screen_mouse(virtual_mouse_pos, surf_size)

        self._load_background()

        # 1. Backdrop (custom art if available, else procedural warm study desk)
        if self.bg_img_raw is not None:
            surface.fill(COLOR_BG_BACKDROP)
            if (
                self._scaled_bg_cache is None
                or self._scaled_bg_cache[0] != surf_size
            ):
                scaled = pygame.transform.scale(self.bg_img_raw, surf_size)
                self._scaled_bg_cache = (surf_size, scaled)
            surface.blit(self._scaled_bg_cache[1], (0, 0))
            dim = pygame.Surface(surf_size, pygame.SRCALPHA)
            dim.fill((16, 12, 10, 135))
            surface.blit(dim, (0, 0))
        else:
            surface.blit(self._get_procedural_backdrop(surf_size), (0, 0))

        # Subtle floating candlelit dust motes across the backdrop
        self._render_ambient_motes(surface, surf_size)

        # 2. Leather-bound Parchment Folio Container with Gold Corner Filigree
        panel = self._get_panel_rect(surf_size)
        shadow_rect = panel.move(0, 8)
        pygame.draw.rect(surface, (8, 5, 4), shadow_rect, border_radius=14)
        pygame.draw.rect(surface, COLOR_FOLIO_OUTER, panel, border_radius=14)
        pygame.draw.rect(
            surface, COLOR_FOLIO_BORDER, panel, width=3, border_radius=14
        )
        self._render_corner_filigree(surface, panel)

        inner = panel.inflate(-22, -22)
        pygame.draw.rect(surface, COLOR_PARCHMENT, inner, border_radius=9)
        pygame.draw.rect(surface, COLOR_RULE, inner, width=1, border_radius=9)

        # 3. Masthead (QuillForge Title, Tagline & Ornamental Divider)
        logo_surf = self.font_logo.render("QuillForge", True, COLOR_INK_DARK)
        surface.blit(
            logo_surf,
            (panel.centerx - logo_surf.get_width() // 2, panel.y + 30),
        )

        tagline_surf = self.font_tagline.render(
            "Literary Craft & Retro CRT Word Processor", True, COLOR_INK_MUTED
        )
        surface.blit(
            tagline_surf,
            (panel.centerx - tagline_surf.get_width() // 2, panel.y + 82),
        )

        # Ornamental rule with center diamond
        rule_y = panel.y + 112
        pygame.draw.line(
            surface, COLOR_RULE, (panel.x + 56, rule_y), (panel.centerx - 14, rule_y), 1
        )
        pygame.draw.line(
            surface, COLOR_RULE, (panel.centerx + 14, rule_y), (panel.right - 56, rule_y), 1
        )
        diamond = [
            (panel.centerx, rule_y - 4),
            (panel.centerx + 5, rule_y),
            (panel.centerx, rule_y + 4),
            (panel.centerx - 5, rule_y),
        ]
        pygame.draw.polygon(surface, COLOR_GOLD_ACCENT, diamond)

        # 4. Active Sub-View
        if self.mode == "MAIN":
            self._render_main_menu(surface, panel, (mx, my))
        elif self.mode in ("NEW_GAME_SLOTS", "LOAD_GAME_SLOTS"):
            self._render_slot_select(surface, panel, (mx, my))
        elif self.mode == "CONFIRM_OVERWRITE":
            self._render_confirm_overwrite(surface, panel, (mx, my))

        # 5. Footer Controls Hint
        footer_text = (
            "Arrows / Click to Select  |  Enter to Confirm  |  Tab Next Tip  |  F11 Fullscreen"
            if self.mode == "MAIN"
            else "Click a Slot to Continue  |  ESC to Return"
        )
        footer_surf = self.font_small.render(footer_text, True, COLOR_INK_FAINT)
        surface.blit(
            footer_surf,
            (panel.centerx - footer_surf.get_width() // 2, panel.bottom - 28),
        )

    def _render_ambient_motes(
        self, surface: pygame.Surface, surf_size: Tuple[int, int]
    ) -> None:
        """Draws soft drifting dust motes in the warm desk lamplight."""
        sw, sh = surf_size
        mote_layer = pygame.Surface(surf_size, pygame.SRCALPHA)
        for mote in self._dust_motes:
            pulse = 0.5 + 0.5 * math.sin(self._anim_time * 1.8 + mote["phase"])
            alpha = int(28 + pulse * 62)
            mx = int(mote["x"] * sw)
            my = int(mote["y"] * sh)
            rad = max(1, int(round(mote["r"])))
            pygame.draw.circle(mote_layer, (245, 200, 128, alpha), (mx, my), rad)
        surface.blit(mote_layer, (0, 0))

    @staticmethod
    def _render_corner_filigree(surface: pygame.Surface, panel: pygame.Rect) -> None:
        """Draws brass bookbinding corner accents on the outer leather cover."""
        arm = 22
        inset = 5
        corners = [
            (panel.left + inset, panel.top + inset, 1, 1),
            (panel.right - inset, panel.top + inset, -1, 1),
            (panel.left + inset, panel.bottom - inset, 1, -1),
            (panel.right - inset, panel.bottom - inset, -1, -1),
        ]
        for cx, cy, dx, dy in corners:
            pygame.draw.line(
                surface, COLOR_GOLD_ACCENT, (cx, cy), (cx + dx * arm, cy), 2
            )
            pygame.draw.line(
                surface, COLOR_GOLD_ACCENT, (cx, cy), (cx, cy + dy * arm), 2
            )

    def _render_main_menu(
        self,
        surface: pygame.Surface,
        panel: pygame.Rect,
        mouse_pos: Tuple[int, int],
    ) -> None:
        """Renders the 3 primary buttons plus the rotating Writer's Desk Tip card."""
        mx, my = mouse_pos
        buttons = self._get_main_buttons(panel)

        for idx, (action_key, label, sub, rect) in enumerate(buttons):
            hovered = rect.collidepoint(mx, my)
            if hovered:
                self.selected_index = idx
            active = hovered or (self.selected_index == idx)

            is_primary = action_key == "NEW_GAME"
            if is_primary:
                bg = COLOR_BTN_PRIMARY_HOVER if active else COLOR_BTN_PRIMARY_FILL
                border = COLOR_FOLIO_BORDER
                title_color = COLOR_BTN_PRIMARY_TEXT
                sub_color = (205, 188, 160)
            else:
                bg = COLOR_BTN_HOVER_FILL if active else COLOR_BTN_IDLE_FILL
                border = COLOR_BTN_HOVER_BORDER if active else COLOR_BTN_IDLE_BORDER
                title_color = COLOR_INK_DARK
                sub_color = COLOR_INK_MUTED

            pygame.draw.rect(surface, bg, rect, border_radius=6)
            pygame.draw.rect(
                surface, border, rect, width=2 if active else 1, border_radius=6
            )

            # Left numeric emblem badge
            badge_rect = pygame.Rect(rect.x + 12, rect.y + 10, 38, 38)
            pygame.draw.rect(surface, COLOR_BADGE_BG, badge_rect, border_radius=4)
            pygame.draw.rect(
                surface, COLOR_BADGE_BORDER, badge_rect, width=1, border_radius=4
            )
            emblem = ("I", "II", "III")[idx]
            emblem_surf = self.font_badge.render(emblem, True, COLOR_BADGE_TEXT)
            surface.blit(
                emblem_surf,
                (
                    badge_rect.centerx - emblem_surf.get_width() // 2,
                    badge_rect.centery - emblem_surf.get_height() // 2,
                ),
            )

            title_surf = self.font_title.render(label, True, title_color)
            surface.blit(title_surf, (rect.x + 62, rect.y + 8))

            sub_fit = fit_text(
                sub, self.font_small, max(60, rect.width - 76), ellipsis=True
            )
            sub_surf = self.font_small.render(sub_fit, True, sub_color)
            surface.blit(sub_surf, (rect.x + 62, rect.y + 31))

        # Writer's Desk Tip Card (loaded from data/writer_tips.json)
        self._render_writer_tip_card(surface, panel, mouse_pos)

    def _render_writer_tip_card(
        self,
        surface: pygame.Surface,
        panel: pygame.Rect,
        mouse_pos: Tuple[int, int],
    ) -> None:
        """Renders the interactive beginner writing & craft tip card from JSON."""
        if not self.writer_tips:
            return

        tip_rect = self._get_tip_card_rect(panel)
        hovered = tip_rect.collidepoint(*mouse_pos)
        tip = self.writer_tips[self.tip_index % len(self.writer_tips)]

        card_bg = (224, 211, 185) if hovered else COLOR_PARCHMENT_INNER
        card_border = COLOR_BTN_HOVER_BORDER if hovered else COLOR_BTN_IDLE_BORDER
        pygame.draw.rect(surface, card_bg, tip_rect, border_radius=7)
        pygame.draw.rect(surface, card_border, tip_rect, width=1, border_radius=7)

        # Left gold bookmark accent bar
        accent_rect = pygame.Rect(tip_rect.x, tip_rect.y, 5, tip_rect.height)
        pygame.draw.rect(
            surface,
            COLOR_GOLD_ACCENT,
            accent_rect,
            border_top_left_radius=7,
            border_bottom_left_radius=7,
        )

        # Header row: Category pill + Tip Title + Counter / Next prompt
        cat_label = tip["category"]
        cat_surf = self.font_pill.render(cat_label, True, COLOR_BADGE_TEXT)
        pill_w = cat_surf.get_width() + 14
        pill_rect = pygame.Rect(tip_rect.x + 14, tip_rect.y + 10, pill_w, 19)
        pygame.draw.rect(surface, COLOR_BADGE_BG, pill_rect, border_radius=4)
        surface.blit(
            cat_surf,
            (
                pill_rect.centerx - cat_surf.get_width() // 2,
                pill_rect.centery - cat_surf.get_height() // 2,
            ),
        )

        counter_str = f"Tip {self.tip_index + 1}/{len(self.writer_tips)}  [Next >]"
        counter_surf = self.font_small.render(
            counter_str,
            True,
            COLOR_INK_DARK if hovered else COLOR_INK_MUTED,
        )
        surface.blit(
            counter_surf,
            (tip_rect.right - counter_surf.get_width() - 12, tip_rect.y + 11),
        )

        title_max_w = max(80, tip_rect.width - pill_w - counter_surf.get_width() - 42)
        title_fit = fit_text(tip["title"], self.font_body, title_max_w, ellipsis=True)
        title_surf = self.font_body.render(title_fit, True, COLOR_INK_DARK)
        surface.blit(title_surf, (pill_rect.right + 10, tip_rect.y + 10))

        # Wrapped Tip Body (up to 3 crisp lines)
        body_max_w = tip_rect.width - 28
        wrapped = wrap_text(tip["body"], self.font_tip, body_max_w)
        line_h = self.font_tip.get_linesize()
        text_y = tip_rect.y + 34
        for line in wrapped[:3]:
            if text_y + line_h > tip_rect.bottom - 6:
                break
            line_surf = self.font_tip.render(line, True, COLOR_INK_BODY)
            surface.blit(line_surf, (tip_rect.x + 14, text_y))
            text_y += line_h

    def _render_slot_select(
        self,
        surface: pygame.Surface,
        panel: pygame.Rect,
        mouse_pos: Tuple[int, int],
    ) -> None:
        """Renders the 3 retro save slot cards for New Game or File Select."""
        mx, my = mouse_pos
        heading = (
            "Choose a Save Slot for Your New Career"
            if self.mode == "NEW_GAME_SLOTS"
            else "Select a Save File to Load"
        )
        head_surf = self.font_header.render(heading, True, COLOR_INK_DARK)
        surface.blit(
            head_surf,
            (panel.centerx - head_surf.get_width() // 2, panel.y + 124),
        )

        slot_rects, back_rect = self._get_slot_rects(panel)

        for idx, rect in enumerate(slot_rects):
            slot = self.slots_cache[idx]
            hovered = rect.collidepoint(mx, my)
            if hovered:
                self.selected_index = idx
            active = hovered or (self.selected_index == idx)

            bg = COLOR_BTN_HOVER_FILL if active else COLOR_BTN_IDLE_FILL
            border = COLOR_BTN_HOVER_BORDER if active else COLOR_BTN_IDLE_BORDER
            pygame.draw.rect(surface, bg, rect, border_radius=6)
            pygame.draw.rect(
                surface, border, rect, width=2 if active else 1, border_radius=6
            )

            # Slot Number Badge
            badge_rect = pygame.Rect(rect.x + 14, rect.y + 16, 50, 50)
            pygame.draw.rect(surface, COLOR_BADGE_BG, badge_rect, border_radius=5)
            pygame.draw.rect(
                surface, COLOR_BADGE_BORDER, badge_rect, width=1, border_radius=5
            )
            slot_num = self.font_badge.render(f"0{idx + 1}", True, COLOR_BADGE_TEXT)
            surface.blit(
                slot_num,
                (
                    badge_rect.centerx - slot_num.get_width() // 2,
                    badge_rect.centery - slot_num.get_height() // 2,
                ),
            )

            slot_title = f"Save Slot {idx + 1}"
            title_surf = self.font_title.render(slot_title, True, COLOR_INK_DARK)
            surface.blit(title_surf, (rect.x + 78, rect.y + 15))

            exists = bool(slot.get("exists", False))
            coins = int(slot.get("coins", 0))
            level = int(slot.get("level", 1))
            exp = int(slot.get("exp", 0))
            streak = int(slot.get("publish_streak", 0))
            contracts = int(slot.get("active_contracts_count", 0))

            if exists:
                streak_part = f"  |  Streak: {streak}/7d" if streak > 0 else ""
                meta = (
                    f"Level {level} ({exp} EXP)  |  "
                    f"Contracts: {contracts}{streak_part}"
                )
                meta_surf = self.font_small.render(meta, True, COLOR_INK_MUTED)
                surface.blit(meta_surf, (rect.x + 78, rect.y + 44))

                coins_surf = self.font_body.render(f"${coins}", True, COLOR_PAYOUT)
                surface.blit(
                    coins_surf,
                    (rect.right - coins_surf.get_width() - 18, rect.y + 16),
                )

                action_tag = (
                    "Overwrite" if self.mode == "NEW_GAME_SLOTS" else "Continue"
                )
                tag_color = (
                    COLOR_BTN_DANGER_FILL
                    if self.mode == "NEW_GAME_SLOTS"
                    else COLOR_INK_MUTED
                )
                tag_surf = self.font_small.render(action_tag, True, tag_color)
                surface.blit(
                    tag_surf,
                    (rect.right - tag_surf.get_width() - 18, rect.y + 44),
                )
            else:
                empty_msg = (
                    "Empty Slot — Click to Begin"
                    if self.mode == "NEW_GAME_SLOTS"
                    else "Empty Slot — Click to Start Fresh"
                )
                empty_surf = self.font_small.render(empty_msg, True, COLOR_INK_FAINT)
                surface.blit(empty_surf, (rect.x + 78, rect.y + 44))

        # Back Button
        back_hover = back_rect.collidepoint(mx, my)
        pygame.draw.rect(
            surface,
            COLOR_BTN_HOVER_FILL if back_hover else COLOR_BTN_IDLE_FILL,
            back_rect,
            border_radius=5,
        )
        pygame.draw.rect(
            surface,
            COLOR_BTN_HOVER_BORDER if back_hover else COLOR_BTN_IDLE_BORDER,
            back_rect,
            width=1,
            border_radius=5,
        )
        back_surf = self.font_body.render("< Back", True, COLOR_INK_DARK)
        surface.blit(
            back_surf,
            (
                back_rect.centerx - back_surf.get_width() // 2,
                back_rect.centery - back_surf.get_height() // 2,
            ),
        )

    def _render_confirm_overwrite(
        self,
        surface: pygame.Surface,
        panel: pygame.Rect,
        mouse_pos: Tuple[int, int],
    ) -> None:
        """Renders an overwrite warning when starting a New Game on an occupied slot."""
        mx, my = mouse_pos
        slot_label = (self.pending_overwrite_slot or "save_slot_1").replace("_", " ").title()

        warn_head = self.font_header.render(
            f"Overwrite {slot_label}?", True, COLOR_BTN_DANGER_FILL
        )
        surface.blit(
            warn_head,
            (panel.centerx - warn_head.get_width() // 2, panel.y + 165),
        )

        msg_lines = [
            f"{slot_label} already contains saved career progress.",
            "Starting a New Game will permanently reset its coins,",
            "level, published works, and active contracts.",
        ]
        for idx, line in enumerate(msg_lines):
            line_surf = self.font_body.render(line, True, COLOR_INK_BODY)
            surface.blit(
                line_surf,
                (
                    panel.centerx - line_surf.get_width() // 2,
                    panel.y + 215 + idx * 26,
                ),
            )

        confirm_rect, cancel_rect = self._get_confirm_rects(panel)

        confirm_hover = confirm_rect.collidepoint(mx, my) or self.selected_index == 0
        pygame.draw.rect(
            surface,
            COLOR_BTN_DANGER_HOVER if confirm_hover else COLOR_BTN_DANGER_FILL,
            confirm_rect,
            border_radius=5,
        )
        confirm_lbl = self.font_body.render("Overwrite & Start", True, (255, 255, 255))
        surface.blit(
            confirm_lbl,
            (
                confirm_rect.centerx - confirm_lbl.get_width() // 2,
                confirm_rect.centery - confirm_lbl.get_height() // 2,
            ),
        )

        cancel_hover = cancel_rect.collidepoint(mx, my) or self.selected_index == 1
        pygame.draw.rect(
            surface,
            COLOR_BTN_HOVER_FILL if cancel_hover else COLOR_BTN_IDLE_FILL,
            cancel_rect,
            border_radius=5,
        )
        pygame.draw.rect(
            surface, COLOR_BTN_IDLE_BORDER, cancel_rect, width=1, border_radius=5
        )
        cancel_lbl = self.font_body.render("Cancel", True, COLOR_INK_DARK)
        surface.blit(
            cancel_lbl,
            (
                cancel_rect.centerx - cancel_lbl.get_width() // 2,
                cancel_rect.centery - cancel_lbl.get_height() // 2,
            ),
        )