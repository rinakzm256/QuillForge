from __future__ import annotations
import os
import pygame
from typing import Optional, List, Dict, Any, Tuple, Callable


class Player:
    """Animated Player Entity with customizable feet-anchored collision."""

    def __init__(self, x: float = 120.0, y: float = 140.0, speed: float = 110.0):
        self.pos = pygame.math.Vector2(x, y)
        self.base_speed = speed
        self.speed = speed

        # Native Frame Dimensions (Updated dynamically during sprite load)
        self.frame_width = 32
        self.frame_height = 32
        self.num_frames = 4

        # Hitbox Dimensions 
        self.hitbox_w = 15  # Pixels wide (centered horizontally)
        self.hitbox_h = 15  # Pixels high (anchored to bottom edge)

        # Direction & Animation Control
        self.direction = "front"
        self.is_moving = False
        self.frame_index = 0.0
        self.base_animation_speed = 4.0
        self.animation_speed = 4.0

        self.animations: Dict[str, List[pygame.Surface]] = {}
        self._load_sprites()

        # Initialize rect after sprite load
        self.rect = pygame.Rect(0, 0, self.hitbox_w, self.hitbox_h)
        self.sync_hitbox()

    @property
    def hitbox_offset_x(self) -> int:
        """Horizontally centers hitbox relative to frame width."""
        return (self.frame_width - self.hitbox_w) // 2

    @property
    def hitbox_offset_y(self) -> int:
        """Anchors hitbox strictly to the bottom edge of the sprite frame."""
        return self.frame_height - self.hitbox_h

    def _load_sprites(self) -> None:
        """Slices sprite sheets and updates frame_width and frame_height from loaded PNGs."""
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        sprites_dir = os.path.join(base_dir, "assets", "sprites", "player")

        anim_files = [
            "idle_front", "idle_back", "idle_left", "idle_right",
            "walk_front", "walk_back", "walk_left", "walk_right",
        ]

        for anim_name in anim_files:
            file_path = os.path.join(sprites_dir, f"{anim_name}.png")
            frames: List[pygame.Surface] = []

            if os.path.exists(file_path):
                try:
                    sheet = pygame.image.load(file_path).convert_alpha()
                    sheet_w = sheet.get_width()
                    sheet_h = sheet.get_height()

                    frame_w = sheet_w // self.num_frames if sheet_w >= self.num_frames else sheet_w
                    frame_h = sheet_h

                    self.frame_width = frame_w
                    self.frame_height = frame_h

                    count = self.num_frames if sheet_w >= self.num_frames else 1

                    for i in range(count):
                        frame_surf = pygame.Surface((frame_w, frame_h), pygame.SRCALPHA)
                        src_rect = pygame.Rect(i * frame_w, 0, frame_w, frame_h)
                        frame_surf.blit(sheet, (0, 0), area=src_rect)
                        frames.append(frame_surf)
                except Exception as e:
                    print(f"[Player Warning] Failed loading {file_path}: {e}")
                    frames = [self._create_fallback_frame()]
            else:
                frames = [self._create_fallback_frame()]

            self.animations[anim_name] = frames

    def _create_fallback_frame(self) -> pygame.Surface:
        surf = pygame.Surface((self.frame_width, self.frame_height), pygame.SRCALPHA)
        surf.fill((200, 100, 250))
        return surf

    def sync_hitbox(self) -> None:
        """Syncs feet collision rectangle with active world position and dynamic offsets."""
        self.rect.width = self.hitbox_w
        self.rect.height = self.hitbox_h
        self.rect.x = int(self.pos.x + self.hitbox_offset_x)
        self.rect.y = int(self.pos.y + self.hitbox_offset_y)

    def handle_input(self) -> pygame.Vector2:
        keys = pygame.key.get_pressed()
        move_vec = pygame.math.Vector2(0, 0)

        # Run mechanics (Hold Shift to sprint)
        if keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT]:
            self.speed = self.base_speed * 1.6
            self.animation_speed = self.base_animation_speed * 1.5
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

    def update(
        self,
        dt: float,
        walkable_polygons: Optional[List[Dict[str, Any]]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
    ) -> None:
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

            can_move_x = True
            if is_point_walkable_fn:
                # Test all 4 corners of the proposed horizontal hitbox
                corners_x = [
                    (test_rect_x.left, test_rect_x.top),
                    (test_rect_x.right, test_rect_x.top),
                    (test_rect_x.left, test_rect_x.bottom),
                    (test_rect_x.right, test_rect_x.bottom),
                ]
                if not all(is_point_walkable_fn(pt) for pt in corners_x):
                    can_move_x = False

            if can_move_x and solid_rects:
                for s in solid_rects:
                    if test_rect_x.colliderect(s):
                        can_move_x = False
                        break

            if can_move_x:
                self.pos.x = next_x

            # Vertical Movement
            next_y = self.pos.y + move_vec.y * self.speed * dt
            
            test_rect_y = pygame.Rect(
                int(self.pos.x + self.hitbox_offset_x),
                int(next_y + self.hitbox_offset_y),
                self.hitbox_w,
                self.hitbox_h,
            )

            can_move_y = True
            if is_point_walkable_fn:
                # Test all 4 corners of the proposed vertical hitbox
                corners_y = [
                    (test_rect_y.left, test_rect_y.top),
                    (test_rect_y.right, test_rect_y.top),
                    (test_rect_y.left, test_rect_y.bottom),
                    (test_rect_y.right, test_rect_y.bottom),
                ]
                if not all(is_point_walkable_fn(pt) for pt in corners_y):
                    can_move_y = False

            if can_move_y and solid_rects:
                for s in solid_rects:
                    if test_rect_y.colliderect(s):
                        can_move_y = False
                        break

            if can_move_y:
                self.pos.y = next_y

            self.sync_hitbox()

        # Always progress the frame index so idle animations don't freeze
        self.frame_index += self.animation_speed * dt
        if self.frame_index >= self.num_frames:
            self.frame_index -= self.num_frames

    def get_current_frame(self) -> pygame.Surface:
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
        camera_offset: Optional[pygame.Vector2] = None,
    ) -> None:
        ox = int(camera_offset.x) if camera_offset else 0
        oy = int(camera_offset.y) if camera_offset else 0

        frame = self.get_current_frame()
        render_pos = (int(self.pos.x - ox), int(self.pos.y - oy))
        surface.blit(frame, render_pos)