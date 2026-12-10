"""In-game overworld pause and exit-to-title overlay for QuillForge 3.0."""

from __future__ import annotations

from typing import Any, List, Optional, Tuple

import pygame

from ui_core.font_cache import get_font_cache

__all__ = ["PauseMenuView"]

# Parchment & Ink Palette (matching TitleScreenView & BookshelfView)
COLOR_FOLIO_OUTER = (64, 42, 28)
COLOR_FOLIO_BORDER = (160, 120, 80)
COLOR_PARCHMENT = (242, 233, 214)
COLOR_INK_DARK = (40, 32, 24)
COLOR_INK_BODY = (55, 48, 42)
COLOR_INK_MUTED = (105, 95, 85)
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


class PauseMenuView:
    """Overworld pause modal allowing the player to resume or return to the Title Screen."""

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
    ) -> None:
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.is_open: bool = False
        self.selected_index: int = 0
        self._last_surface_size: Tuple[int, int] = (1280, 720)

        pygame.font.init()
        fonts = get_font_cache()
        self.font_header = fonts.get("Georgia", 24, bold=True)
        self.font_sub = fonts.get("Segoe UI", 13)
        self.font_btn = fonts.get("Trebuchet MS", 16, bold=True)
        self.font_hint = fonts.get("Segoe UI", 12)

    def open(self) -> None:
        """Opens the pause menu."""
        self.is_open = True
        self.selected_index = 0

    def close(self) -> None:
        """Closes the pause menu and resumes overworld gameplay."""
        self.is_open = False

    def _get_panel_rect(self, surface_size: Tuple[int, int]) -> pygame.Rect:
        sw, sh = surface_size
        panel_w = min(460, max(360, int(sw * 0.38)))
        panel_h = 280
        return pygame.Rect(
            (sw - panel_w) // 2,
            (sh - panel_h) // 2,
            panel_w,
            panel_h,
        )

    def _get_buttons(
        self, panel: pygame.Rect
    ) -> List[Tuple[str, str, pygame.Rect]]:
        btn_w = panel.width - 96
        btn_h = 46
        bx = panel.x + 48
        start_y = panel.y + 124
        gap = 14
        return [
            (
                "RESUME",
                "Resume Game",
                pygame.Rect(bx, start_y, btn_w, btn_h),
            ),
            (
                "TITLE",
                "Return to Title Screen",
                pygame.Rect(bx, start_y + btn_h + gap, btn_w, btn_h),
            ),
        ]

    def _trigger_action(self, action_key: str) -> None:
        if action_key == "RESUME":
            self.close()
        elif action_key == "TITLE":
            self.close()
            if self.event_bus and hasattr(self.event_bus, "emit"):
                self.event_bus.emit("RETURN_TO_TITLE")

    def process_event(
        self,
        event: pygame.event.Event,
        mouse_pos: Tuple[int, int] = (0, 0),
        surface: Optional[pygame.Surface] = None,
    ) -> bool:
        """Processes keyboard and mouse events while paused."""
        if not self.is_open:
            return False

        target = surface if surface is not None else pygame.display.get_surface()
        surf_size = (
            target.get_size() if target is not None else self._last_surface_size
        )
        panel = self._get_panel_rect(surf_size)
        mx, my = (
            (int(event.pos[0]), int(event.pos[1]))
            if hasattr(event, "pos")
            else (int(mouse_pos[0]), int(mouse_pos[1]))
        )

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
                return True
            if event.key in (pygame.K_UP, pygame.K_DOWN, pygame.K_w, pygame.K_s):
                self.selected_index = 1 - self.selected_index
                return True
            if event.key in (pygame.K_RETURN, pygame.K_SPACE):
                keys = ("RESUME", "TITLE")
                self._trigger_action(keys[self.selected_index])
                return True

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if not panel.collidepoint(mx, my):
                self.close()
                return True
            for idx, (action_key, _, rect) in enumerate(self._get_buttons(panel)):
                if rect.collidepoint(mx, my):
                    self.selected_index = idx
                    self._trigger_action(action_key)
                    return True

        return True

    def render(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        """Draws a dimmed backdrop and centered parchment pause card."""
        if not self.is_open:
            return

        surf_size = surface.get_size()
        self._last_surface_size = surf_size
        mx, my = int(virtual_mouse_pos[0]), int(virtual_mouse_pos[1])

        # Dimmed overworld backdrop
        dim = pygame.Surface(surf_size, pygame.SRCALPHA)
        dim.fill((14, 10, 8, 155))
        surface.blit(dim, (0, 0))

        # Parchment folio card
        panel = self._get_panel_rect(surf_size)
        pygame.draw.rect(
            surface, (10, 8, 6), panel.move(0, 5), border_radius=10
        )
        pygame.draw.rect(surface, COLOR_FOLIO_OUTER, panel, border_radius=10)
        pygame.draw.rect(
            surface, COLOR_FOLIO_BORDER, panel, width=2, border_radius=10
        )

        inner = panel.inflate(-16, -16)
        pygame.draw.rect(surface, COLOR_PARCHMENT, inner, border_radius=7)
        pygame.draw.rect(surface, COLOR_RULE, inner, width=1, border_radius=7)

        # Header & Save Status
        head_surf = self.font_header.render("Game Paused", True, COLOR_INK_DARK)
        surface.blit(
            head_surf,
            (panel.centerx - head_surf.get_width() // 2, panel.y + 26),
        )

        slot_label = "Save Slot 1"
        if self.save_manager is not None and hasattr(
            self.save_manager, "slot_name"
        ):
            slot_label = str(self.save_manager.slot_name).replace("_", " ").title()

        sub_surf = self.font_sub.render(
            f"Active File: {slot_label}  (Auto-Saved)",
            True,
            COLOR_INK_MUTED,
        )
        surface.blit(
            sub_surf,
            (panel.centerx - sub_surf.get_width() // 2, panel.y + 62),
        )

        pygame.draw.line(
            surface,
            COLOR_RULE,
            (panel.x + 36, panel.y + 92),
            (panel.right - 36, panel.y + 92),
            1,
        )

        # Buttons
        for idx, (action_key, label, rect) in enumerate(self._get_buttons(panel)):
            hovered = rect.collidepoint(mx, my)
            if hovered:
                self.selected_index = idx
            active = hovered or (self.selected_index == idx)

            if action_key == "RESUME":
                bg = COLOR_BTN_PRIMARY_HOVER if active else COLOR_BTN_PRIMARY_FILL
                border = COLOR_FOLIO_BORDER
                txt_col = COLOR_BTN_PRIMARY_TEXT
            else:
                bg = COLOR_BTN_DANGER_HOVER if active else COLOR_BTN_DANGER_FILL
                border = (115, 32, 28)
                txt_col = (255, 255, 255)

            pygame.draw.rect(surface, bg, rect, border_radius=6)
            pygame.draw.rect(
                surface, border, rect, width=2 if active else 1, border_radius=6
            )

            lbl_surf = self.font_btn.render(label, True, txt_col)
            surface.blit(
                lbl_surf,
                (
                    rect.centerx - lbl_surf.get_width() // 2,
                    rect.centery - lbl_surf.get_height() // 2,
                ),
            )

        # Footer hint
        hint_surf = self.font_hint.render(
            "Press [ESC] to Resume", True, COLOR_INK_MUTED
        )
        surface.blit(
            hint_surf,
            (panel.centerx - hint_surf.get_width() // 2, panel.bottom - 28),
        )