"""Animated player avatar with feet-anchored collision and directional sprite sheets."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

import pygame

__all__ = ["Player"]


class Player:
    """Animated Player Entity with customizable feet-anchored collision."""

    ANIMATION_NAMES: Tuple[str, ...] = (
        "idle_front",
        "idle_back",
        "idle_left",
        "idle_right",
        "walk_front",
        "walk_back",
        "walk_left",
        "walk_right",
    )
    SPRINT_SPEED_MULTIPLIER: float = 1.6
    SPRINT_ANIM_MULTIPLIER: float = 1.5

    def __init__(
        self,
        x: float = 120.0,
        y: float = 140.0,
        speed: float = 110.0,
        sprites_dir: Optional[str | Path] = None,
    ) -> None:
        self.pos = pygame.math.Vector2(x, y)
        self.base_speed: float = speed
        self.speed: float = speed

        # Native Frame Dimensions (updated dynamically during sprite load)
        self.frame_width: int = 32
        self.frame_height: int = 32
        self.num_frames: int = 4

        # Hitbox Dimensions
        self.hitbox_w: int = 15  # Pixels wide (centered horizontally)
        self.hitbox_h: int = 15  # Pixels high (anchored to bottom edge)

        # Direction & Animation Control
        self.direction: str = "front"
        self.is_moving: bool = False
        self.frame_index: float = 0.0
        self.base_animation_speed: float = 4.0
        self.animation_speed: float = 4.0

        resolved_sprites_dir = (
            Path(sprites_dir)
            if sprites_dir is not None
            else self._resolve_default_sprites_dir()
        )
        self.animations: Dict[str, List[pygame.Surface]] = {}
        self._load_sprites(resolved_sprites_dir)

        # Initialize rect after sprite load
        self.rect = pygame.Rect(0, 0, self.hitbox_w, self.hitbox_h)
        self.sync_hitbox()

    @staticmethod
    def _resolve_default_sprites_dir() -> Path:
        """Resolves ``assets/sprites/player`` in PyInstaller's bundle or ``<repo_root>``."""
        meipass = getattr(sys, "_MEIPASS", None)
        base_root = Path(meipass) if meipass else Path(__file__).resolve().parents[2]
        return base_root / "assets" / "sprites" / "player"

    @property
    def hitbox_offset_x(self) -> int:
        """Horizontally centers hitbox relative to frame width."""
        return (self.frame_width - self.hitbox_w) // 2

    @property
    def hitbox_offset_y(self) -> int:
        """Anchors hitbox strictly to the bottom edge of the sprite frame."""
        return self.frame_height - self.hitbox_h

    @property
    def sort_y(self) -> int:
        """Bottom-edge world Y coordinate used for Painter's Algorithm Y-sorting."""
        return int(self.rect.bottom)

    def _load_sprites(self, sprites_dir: Path) -> None:
        """Slices sprite sheets and updates frame dimensions from loaded PNGs."""
        for anim_name in self.ANIMATION_NAMES:
            file_path = sprites_dir / f"{anim_name}.png"
            frames: List[pygame.Surface] = []

            if file_path.exists():
                try:
                    sheet = pygame.image.load(str(file_path)).convert_alpha()
                    sheet_w = sheet.get_width()
                    sheet_h = sheet.get_height()

                    frame_w = (
                        sheet_w // self.num_frames
                        if sheet_w >= self.num_frames
                        else sheet_w
                    )
                    frame_h = sheet_h

                    self.frame_width = frame_w
                    self.frame_height = frame_h

                    count = self.num_frames if sheet_w >= self.num_frames else 1
                    for idx in range(count):
                        frame_surf = pygame.Surface(
                            (frame_w, frame_h), pygame.SRCALPHA
                        )
                        src_rect = pygame.Rect(idx * frame_w, 0, frame_w, frame_h)
                        frame_surf.blit(sheet, (0, 0), area=src_rect)
                        frames.append(frame_surf)
                except Exception as exc:
                    print(f"[Player Warning] Failed loading {file_path}: {exc}")
                    frames = [self._create_fallback_frame()]
            else:
                frames = [self._create_fallback_frame()]

            self.animations[anim_name] = frames

    def _create_fallback_frame(self) -> pygame.Surface:
        """Creates a fallback sprite frame if PNG assets are unavailable."""
        surf = pygame.Surface((self.frame_width, self.frame_height), pygame.SRCALPHA)
        surf.fill((200, 100, 250))
        return surf

    def sync_hitbox(self) -> None:
        """Syncs feet collision rectangle with active world position and dynamic offsets."""
        self.rect.width = self.hitbox_w
        self.rect.height = self.hitbox_h
        self.rect.x = int(self.pos.x + self.hitbox_offset_x)
        self.rect.y = int(self.pos.y + self.hitbox_offset_y)

    def handle_input(self) -> pygame.math.Vector2:
        """Polls keyboard movement and sprint inputs and returns a normalized direction vector."""
        keys = pygame.key.get_pressed()
        move_vec = pygame.math.Vector2(0.0, 0.0)

        if keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]:
            self.speed = self.base_speed * self.SPRINT_SPEED_MULTIPLIER
            self.animation_speed = self.base_animation_speed * self.SPRINT_ANIM_MULTIPLIER
        else:
            self.speed = self.base_speed
            self.animation_speed = self.base_animation_speed

        if keys[pygame.K_w] or keys[pygame.K_UP]:
            move_vec.y -= 1.0
        if keys[pygame.K_s] or keys[pygame.K_DOWN]:
            move_vec.y += 1.0
        if keys[pygame.K_a] or keys[pygame.K_LEFT]:
            move_vec.x -= 1.0
        if keys[pygame.K_d] or keys[pygame.K_RIGHT]:
            move_vec.x += 1.0

        if move_vec.length_squared() > 0:
            move_vec = move_vec.normalize()

        return move_vec

    def _can_occupy_rect(
        self,
        candidate_rect: pygame.Rect,
        solid_rects: Optional[List[pygame.Rect]],
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]],
    ) -> bool:
        """Validates that all four hitbox corners lie on walkable terrain and clear solids."""
        if is_point_walkable_fn is not None:
            corners = (
                (float(candidate_rect.left), float(candidate_rect.top)),
                (float(candidate_rect.right), float(candidate_rect.top)),
                (float(candidate_rect.left), float(candidate_rect.bottom)),
                (float(candidate_rect.right), float(candidate_rect.bottom)),
            )
            if not all(is_point_walkable_fn(pt) for pt in corners):
                return False

        if solid_rects:
            for solid in solid_rects:
                if candidate_rect.colliderect(solid):
                    return False

        return True

    def update(
        self,
        dt: float,
        walkable_polygons: Optional[List[Dict[str, Any]]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
    ) -> None:
        """Advances player movement with axis-separated collision and sprite frame animation."""
        move_vec = self.handle_input()
        self.is_moving = move_vec.length_squared() > 0

        if self.is_moving:
            if abs(move_vec.x) > abs(move_vec.y):
                self.direction = "right" if move_vec.x > 0 else "left"
            else:
                self.direction = "front" if move_vec.y > 0 else "back"

            # Horizontal Movement
            next_x = self.pos.x + move_vec.x * self.speed * dt
            test_rect_x = pygame.Rect(
                int(next_x + self.hitbox_offset_x),
                int(self.pos.y + self.hitbox_offset_y),
                self.hitbox_w,
                self.hitbox_h,
            )
            if self._can_occupy_rect(test_rect_x, solid_rects, is_point_walkable_fn):
                self.pos.x = next_x

            # Vertical Movement
            next_y = self.pos.y + move_vec.y * self.speed * dt
            test_rect_y = pygame.Rect(
                int(self.pos.x + self.hitbox_offset_x),
                int(next_y + self.hitbox_offset_y),
                self.hitbox_w,
                self.hitbox_h,
            )
            if self._can_occupy_rect(test_rect_y, solid_rects, is_point_walkable_fn):
                self.pos.y = next_y

            self.sync_hitbox()

        self.frame_index += self.animation_speed * dt
        if self.frame_index >= self.num_frames:
            self.frame_index -= self.num_frames

    def get_current_frame(self) -> pygame.Surface:
        """Returns the active directional idle or walk sprite frame."""
        state_prefix = "walk" if self.is_moving else "idle"
        anim_key = f"{state_prefix}_{self.direction}"
        frames = self.animations.get(anim_key, self.animations.get("idle_front", []))
        if not frames:
            return self._create_fallback_frame()
        idx = int(self.frame_index) % len(frames)
        return frames[idx]

    def render(
        self,
        surface: pygame.Surface,
        camera_offset: Optional[pygame.math.Vector2] = None,
    ) -> None:
        """Blits the active player sprite frame onto ``surface`` adjusted by ``camera_offset``."""
        ox = int(camera_offset.x) if camera_offset else 0
        oy = int(camera_offset.y) if camera_offset else 0

        frame = self.get_current_frame()
        render_pos = (int(self.pos.x - ox), int(self.pos.y - oy))
        surface.blit(frame, render_pos)