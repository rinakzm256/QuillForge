"""Backdrop animation slicing and 4-tier NPC splash portrait resolution."""

from __future__ import annotations

import os
import sys
from typing import Dict, List, Optional

import pygame

__all__ = ["NPCMenuAssetManager"]


class NPCMenuAssetManager:
    """Manages 320x180 backdrop animation slicing/playback and NPC splash art resolution."""

    NATIVE_W: int = 320
    NATIVE_H: int = 180
    ANIM_FPS: float = 30.0

    def __init__(self) -> None:
        self._bg_frames: List[pygame.Surface] = []
        self._bg_loaded: bool = False
        self._bg_load_failed: bool = False
        self._bg_aspect: float = 16.0 / 9.0

        self._anim_timer: float = 0.0
        self._anim_duration: float = 0.30
        self._anim_finished: bool = False

        self._splash_cache: Dict[str, pygame.Surface] = {}

    @property
    def aspect_ratio(self) -> float:
        """Returns the native aspect ratio of the loaded backdrop frames."""
        self.ensure_backdrop_loaded()
        return self._bg_aspect

    @staticmethod
    def resolve_asset_path(rel_or_abs_path: str) -> str:
        """Resolves a relative asset path in PyInstaller's bundle or the project root."""
        if os.path.isabs(rel_or_abs_path):
            return rel_or_abs_path

        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = os.path.join(meipass, rel_or_abs_path)
            if os.path.exists(bundled):
                return bundled

        if os.path.exists(rel_or_abs_path):
            return rel_or_abs_path

        base_dir = meipass or os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        )
        return os.path.join(base_dir, rel_or_abs_path)

    @staticmethod
    def _is_frame_empty(frame: pygame.Surface) -> bool:
        """Returns True if a sliced sprite sheet cell has zero non-transparent pixels."""
        bounds = frame.get_bounding_rect(min_alpha=1)
        return bounds.width == 0 or bounds.height == 0

    def ensure_backdrop_loaded(self) -> None:
        """Lazily loads and slices ``assets/ui/overlays/npc_menu.png`` into 320x180 frames."""
        if self._bg_loaded or self._bg_load_failed:
            return

        path = self.resolve_asset_path(os.path.join("assets", "ui", "overlays", "npc_menu.png"))
        if not os.path.exists(path):
            self._bg_load_failed = True
            return

        try:
            sheet = pygame.image.load(path).convert_alpha()
            sw, sh = sheet.get_size()
            frames: List[pygame.Surface] = []

            if sw >= self.NATIVE_W * 2 and sh == self.NATIVE_H:
                count = sw // self.NATIVE_W
                for i in range(count):
                    frame = pygame.Surface((self.NATIVE_W, self.NATIVE_H), pygame.SRCALPHA)
                    frame.blit(
                        sheet,
                        (0, 0),
                        area=pygame.Rect(i * self.NATIVE_W, 0, self.NATIVE_W, self.NATIVE_H),
                    )
                    frames.append(frame)
            elif sh >= self.NATIVE_H * 2 and sw == self.NATIVE_W:
                count = sh // self.NATIVE_H
                for i in range(count):
                    frame = pygame.Surface((self.NATIVE_W, self.NATIVE_H), pygame.SRCALPHA)
                    frame.blit(
                        sheet,
                        (0, 0),
                        area=pygame.Rect(0, i * self.NATIVE_H, self.NATIVE_W, self.NATIVE_H),
                    )
                    frames.append(frame)
            elif sw > self.NATIVE_W and sw % self.NATIVE_W == 0 and sh % self.NATIVE_H == 0:
                cols = sw // self.NATIVE_W
                rows = sh // self.NATIVE_H
                for r in range(rows):
                    for c in range(cols):
                        frame = pygame.Surface((self.NATIVE_W, self.NATIVE_H), pygame.SRCALPHA)
                        frame.blit(
                            sheet,
                            (0, 0),
                            area=pygame.Rect(
                                c * self.NATIVE_W,
                                r * self.NATIVE_H,
                                self.NATIVE_W,
                                self.NATIVE_H,
                            ),
                        )
                        frames.append(frame)
            else:
                frames.append(sheet)

            # Prune trailing transparent grid cells so playback lingers on the last visible frame.
            while len(frames) > 1 and self._is_frame_empty(frames[-1]):
                frames.pop()

            self._bg_frames = frames
            if frames:
                fw, fh = frames[0].get_size()
                self._bg_aspect = fw / max(1, fh)
            self._bg_loaded = True
        except Exception as exc:
            print(f"[NPCMenuAssetManager Warning] Failed to load backdrop '{path}': {exc}")
            self._bg_load_failed = True

    def reset_animation(self) -> None:
        """Resets the one-shot 30 FPS backdrop animation to frame 0."""
        self.ensure_backdrop_loaded()
        self._anim_timer = 0.0
        if len(self._bg_frames) > 1:
            self._anim_duration = (len(self._bg_frames) - 1) / self.ANIM_FPS
        else:
            self._anim_duration = 0.28
        self._anim_finished = False

    def update(self, dt: float) -> None:
        """Advances playback until the final frame is reached."""
        if self._anim_finished:
            return
        self._anim_timer += max(0.0, dt)
        if self._anim_timer >= self._anim_duration:
            self._anim_timer = self._anim_duration
            self._anim_finished = True

    def get_entrance_progress(self) -> float:
        """Returns normalized ``[0.0, 1.0]`` progress shared by backdrop and bottom-up UI."""
        if self._anim_finished or self._anim_duration <= 0.0:
            return 1.0
        return min(1.0, max(0.0, self._anim_timer / self._anim_duration))

    def get_current_backdrop_frame(self) -> Optional[pygame.Surface]:
        """Returns the active backdrop frame for the current animation timestamp."""
        self.ensure_backdrop_loaded()
        if not self._bg_frames:
            return None
        if self._anim_finished:
            return self._bg_frames[-1]
        idx = min(len(self._bg_frames) - 1, int(self._anim_timer * self.ANIM_FPS))
        return self._bg_frames[idx]

    def resolve_splash_art(
        self,
        npc_id: str,
        npc_name: str,
        splash_art_path: Optional[str] = None,
    ) -> pygame.Surface:
        """Loads character splash art via a 4-tier fallback chain.

        Resolution order:
        1. Explicit ``splash_art_path`` from NPC JSON
        2. ``assets/ui/splash/<npc_id>.png``
        3. ``assets/ui/splash/default.png``
        4. High-resolution procedural framed silhouette portrait card
        """
        candidates: List[str] = []
        if splash_art_path:
            candidates.append(self.resolve_asset_path(splash_art_path))
        if npc_id:
            candidates.append(
                self.resolve_asset_path(os.path.join("assets", "ui", "splash", f"{npc_id}.png"))
            )
        candidates.append(
            self.resolve_asset_path(os.path.join("assets", "ui", "splash", "default.png"))
        )

        for candidate in candidates:
            if candidate in self._splash_cache:
                return self._splash_cache[candidate]
            if os.path.isfile(candidate):
                try:
                    img = pygame.image.load(candidate).convert_alpha()
                    self._splash_cache[candidate] = img
                    return img
                except Exception as exc:
                    print(f"[NPCMenuAssetManager Warning] Failed to load splash '{candidate}': {exc}")

        return self._create_fallback_splash(npc_name)

    @staticmethod
    def _create_fallback_splash(npc_name: str) -> pygame.Surface:
        """Generates a crisp high-resolution framed silhouette card when no PNG exists."""
        w, h = 260, 330
        surf = pygame.Surface((w, h), pygame.SRCALPHA)

        pygame.draw.rect(surf, (20, 18, 22, 95), (6, 8, w - 8, h - 8), border_radius=12)

        card_rect = pygame.Rect(0, 0, w - 8, h - 8)
        pygame.draw.rect(surf, (238, 231, 217), card_rect, border_radius=10)
        pygame.draw.rect(surf, (46, 78, 50), card_rect, width=3, border_radius=10)

        inner_rect = pygame.Rect(14, 14, card_rect.width - 28, card_rect.height - 64)
        pygame.draw.rect(surf, (206, 195, 178), inner_rect, border_radius=7)
        pygame.draw.rect(surf, (152, 138, 120), inner_rect, width=2, border_radius=7)

        tick_col = (128, 114, 98)
        pad = 8
        for cx, cy, dx, dy in (
            (inner_rect.left + pad, inner_rect.top + pad, 1, 1),
            (inner_rect.right - pad, inner_rect.top + pad, -1, 1),
            (inner_rect.left + pad, inner_rect.bottom - pad, 1, -1),
            (inner_rect.right - pad, inner_rect.bottom - pad, -1, -1),
        ):
            pygame.draw.line(surf, tick_col, (cx, cy), (cx + dx * 10, cy), 2)
            pygame.draw.line(surf, tick_col, (cx, cy), (cx, cy + dy * 10), 2)

        sil_dark = (68, 78, 86)
        sil_mid = (92, 105, 115)
        center_x = inner_rect.centerx
        head_y = inner_rect.y + int(inner_rect.height * 0.36)

        shoulders_rect = pygame.Rect(
            0, 0, int(inner_rect.width * 0.68), int(inner_rect.height * 0.36)
        )
        shoulders_rect.centerx = center_x
        shoulders_rect.top = head_y + 34
        pygame.draw.ellipse(surf, sil_dark, shoulders_rect)

        pygame.draw.circle(surf, sil_dark, (center_x, head_y), 38)
        pygame.draw.circle(surf, sil_mid, (center_x - 7, head_y - 7), 26)

        plate_rect = pygame.Rect(14, card_rect.bottom - 42, card_rect.width - 28, 28)
        pygame.draw.rect(surf, (52, 43, 36), plate_rect, border_radius=5)
        pygame.draw.rect(surf, (132, 114, 92), plate_rect, width=1, border_radius=5)

        plate_font = pygame.font.SysFont("Trebuchet MS", 16, bold=True)
        label_str = (npc_name or "NPC")[:18]
        lbl = plate_font.render(label_str, True, (244, 237, 224))
        lx = plate_rect.x + (plate_rect.width - lbl.get_width()) // 2
        ly = plate_rect.y + (plate_rect.height - lbl.get_height()) // 2
        surf.blit(lbl, (lx, ly))

        return surf