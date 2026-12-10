from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
import json
import os
from typing import Any, Callable, Dict, List, Optional, Tuple
import pygame


# =====================================================================
# SCRIPT COMMANDS (Polymorphic Steps for ScriptedBehavior)
# =====================================================================

class ScriptCommand(ABC):
    """Abstract base command for sequential NPC scripting."""

    @abstractmethod
    def start(self, npc: NPC) -> None:
        """Called once when the command becomes active."""

    @abstractmethod
    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> bool:
        """Advances the command. Returns True when the command is finished."""


@dataclass
class MoveToCommand(ScriptCommand):
    """Moves the NPC toward a target world coordinate."""
    target_x: float
    target_y: float
    arrival_threshold: float = 2.0

    def start(self, npc: NPC) -> None:
        pass

    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> bool:
        target = pygame.math.Vector2(self.target_x, self.target_y)
        delta = target - npc.pos
        distance = delta.length()

        if distance <= self.arrival_threshold:
            npc.pos.x = self.target_x
            npc.pos.y = self.target_y
            npc.sync_hitbox()
            npc.is_moving = False
            return True

        direction_vec = delta.normalize()
        step_dist = npc.speed * dt
        if step_dist >= distance:
            npc.pos.x = self.target_x
            npc.pos.y = self.target_y
            npc.sync_hitbox()
            npc.is_moving = False
            return True

        moved = npc.move_with_collision(
            direction_vec,
            dt,
            is_point_walkable_fn=is_point_walkable_fn,
            solid_rects=solid_rects,
        )
        return not moved


@dataclass
class WaitCommand(ScriptCommand):
    """Pauses the NPC in idle state for a set duration in seconds."""
    duration: float
    elapsed: float = 0.0

    def start(self, npc: NPC) -> None:
        self.elapsed = 0.0
        npc.is_moving = False

    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> bool:
        npc.is_moving = False
        self.elapsed += dt
        return self.elapsed >= self.duration


@dataclass
class FaceCommand(ScriptCommand):
    """Turns the NPC to face a cardinal direction ('front', 'back', 'left', 'right')."""
    direction: str

    def start(self, npc: NPC) -> None:
        if self.direction in ("front", "back", "left", "right"):
            npc.direction = self.direction
        npc.is_moving = False

    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> bool:
        return True


@dataclass
class CallbackCommand(ScriptCommand):
    """Executes a custom callable hook during a scripted sequence."""
    callback: Callable[[NPC], None]

    def start(self, npc: NPC) -> None:
        self.callback(npc)

    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> bool:
        return True


# =====================================================================
# NPC BEHAVIORS (Strategy Pattern for AI / Movement / Interaction)
# =====================================================================

class NPCBehavior(ABC):
    """Abstract base strategy governing NPC autonomous movement and interaction hooks."""

    def __init__(self, face_player_on_interact: bool = True):
        self.face_player_on_interact = face_player_on_interact
        self.is_paused: bool = False

    @abstractmethod
    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> None:
        """Ticks the behavior each frame."""

    def on_interact(self, npc: NPC, player: Optional[Any] = None) -> None:
        """Hook invoked when the player interacts with the NPC."""
        npc.is_moving = False
        if self.face_player_on_interact and player is not None and hasattr(player, "pos"):
            npc.face_towards(player.pos)


class IdleBehavior(NPCBehavior):
    """Stationary NPC behavior."""

    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> None:
        npc.is_moving = False


class PatrolBehavior(NPCBehavior):
    """Cycles an NPC through a list of world waypoints with optional dwell pauses."""

    def __init__(
        self,
        waypoints: List[Tuple[float, float]],
        wait_duration: float = 1.5,
        loop: bool = True,
        face_player_on_interact: bool = True,
    ):
        super().__init__(face_player_on_interact=face_player_on_interact)
        self.waypoints: List[pygame.math.Vector2] = [
            pygame.math.Vector2(wx, wy) for wx, wy in waypoints
        ]
        self.wait_duration = wait_duration
        self.loop = loop
        self.current_index: int = 0
        self.wait_timer: float = 0.0
        self.finished: bool = False

    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> None:
        if self.is_paused or self.finished or not self.waypoints:
            npc.is_moving = False
            return

        if self.wait_timer > 0.0:
            npc.is_moving = False
            self.wait_timer = max(0.0, self.wait_timer - dt)
            return

        target = self.waypoints[self.current_index]
        delta = target - npc.pos
        distance = delta.length()

        if distance <= 2.0:
            npc.pos.x = target.x
            npc.pos.y = target.y
            npc.sync_hitbox()
            npc.is_moving = False
            self.wait_timer = self.wait_duration
            self._advance_waypoint()
            return

        direction_vec = delta.normalize()
        moved = npc.move_with_collision(
            direction_vec,
            dt,
            is_point_walkable_fn=is_point_walkable_fn,
            solid_rects=solid_rects,
        )
        if not moved:
            self.wait_timer = self.wait_duration
            self._advance_waypoint()

    def _advance_waypoint(self) -> None:
        next_idx = self.current_index + 1
        if next_idx >= len(self.waypoints):
            if self.loop:
                self.current_index = 0
            else:
                self.finished = True
        else:
            self.current_index = next_idx


class ScriptedBehavior(NPCBehavior):
    """Executes an ordered queue of ScriptCommand steps."""

    def __init__(
        self,
        commands: List[ScriptCommand],
        loop: bool = False,
        face_player_on_interact: bool = True,
    ):
        super().__init__(face_player_on_interact=face_player_on_interact)
        self.commands: List[ScriptCommand] = list(commands)
        self.loop = loop
        self.current_index: int = 0
        self._started_current: bool = False
        self.finished: bool = False

    def set_commands(self, commands: List[ScriptCommand], loop: bool = False) -> None:
        self.commands = list(commands)
        self.loop = loop
        self.current_index = 0
        self._started_current = False
        self.finished = False

    def update(
        self,
        npc: NPC,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> None:
        if self.is_paused or self.finished or not self.commands:
            npc.is_moving = False
            return

        cmd = self.commands[self.current_index]
        if not self._started_current:
            cmd.start(npc)
            self._started_current = True

        completed = cmd.update(
            npc,
            dt,
            is_point_walkable_fn=is_point_walkable_fn,
            solid_rects=solid_rects,
        )
        if completed:
            self._started_current = False
            self.current_index += 1
            if self.current_index >= len(self.commands):
                if self.loop:
                    self.current_index = 0
                else:
                    self.finished = True
                    npc.is_moving = False


# =====================================================================
# NPC ENTITY
# =====================================================================

class NPC:
    """
    Object-oriented NPC entity with feet-anchored collision, 4-frame directional
    sprite slicing, Y-sorting, pluggable behaviors, and JSON map placement.
    """

    def __init__(
        self,
        npc_id: str,
        name: str,
        x: float = 160.0,
        y: float = 120.0,
        speed: float = 65.0,
        direction: str = "front",
        title: str = "",
        sprite_path: Optional[str] = None,
        splash_art_path: Optional[str] = None,
        behavior: Optional[NPCBehavior] = None,
        dialogue_root: str = "greeting",
        dialogue_nodes: Optional[Dict[str, Any]] = None,
        offered_projects: Optional[List[str]] = None,
        offered_jobs: Optional[List[str]] = None,
        custom_actions: Optional[List[Dict[str, Any]]] = None,
        interactable: bool = True,
        interaction_radius: float = 28.0,
    ):
        self.npc_id: str = npc_id
        self.name: str = name
        self.title: str = title
        self.pos = pygame.math.Vector2(x, y)
        self.base_speed: float = speed
        self.speed: float = speed

        # Native Frame Dimensions (Updated dynamically during sprite load)
        self.frame_width: int = 32
        self.frame_height: int = 32
        self.num_frames: int = 4

        # Feet-Anchored Hitbox Dimensions (Matches Player contract)
        self.hitbox_w: int = 20
        self.hitbox_h: int = 20

        # Direction & Animation Control
        self.direction: str = direction if direction in ("front", "back", "left", "right") else "front"
        self.is_moving: bool = False
        self.frame_index: float = 0.0
        self.base_animation_speed: float = 4.5
        self.animation_speed: float = 4.5

        # Sprite, Splash & Dialogue Metadata
        self.sprite_path: Optional[str] = sprite_path
        self.splash_art_path: Optional[str] = splash_art_path
        self.dialogue_root: str = dialogue_root
        self.dialogue_nodes: Dict[str, Any] = dialogue_nodes or {}
        self.offered_projects: List[str] = list(offered_projects) if offered_projects else []
        self.offered_jobs: List[str] = list(offered_jobs) if offered_jobs else []
        self.custom_actions: List[Dict[str, Any]] = list(custom_actions) if custom_actions else []
        self.interactable: bool = interactable
        self.interaction_radius: float = interaction_radius

        # Pluggable Movement / Scripting Strategy
        self.behavior: NPCBehavior = behavior if behavior is not None else IdleBehavior()

        # Load Sprites & Initialize Hitbox
        self.animations: Dict[str, List[pygame.Surface]] = {}
        self._load_sprites()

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

    @property
    def sort_y(self) -> int:
        """Bottom Y coordinate used by WorldEngine for painter's-algorithm Y-sorting."""
        return self.rect.bottom

    def _slice_sheet(self, sheet_path: str) -> Optional[List[pygame.Surface]]:
        """Loads and slices a horizontal 4-frame sprite strip from disk."""
        if not os.path.isfile(sheet_path):
            return None
        try:
            sheet = pygame.image.load(sheet_path).convert_alpha()
            sheet_w = sheet.get_width()
            sheet_h = sheet.get_height()

            frame_w = sheet_w // self.num_frames if sheet_w >= self.num_frames else sheet_w
            frame_h = sheet_h

            self.frame_width = frame_w
            self.frame_height = frame_h

            count = self.num_frames if sheet_w >= self.num_frames else 1
            frames: List[pygame.Surface] = []
            for i in range(count):
                frame_surf = pygame.Surface((frame_w, frame_h), pygame.SRCALPHA)
                src_rect = pygame.Rect(i * frame_w, 0, frame_w, frame_h)
                frame_surf.blit(sheet, (0, 0), area=src_rect)
                frames.append(frame_surf)
            return frames
        except Exception as exc:
            print(f"[NPC Warning] Failed loading '{sheet_path}': {exc}")
            return None

    def _load_sprites(self) -> None:
        """
        Resolves and slices directional sprite sheets using self.sprite_path if provided
        (either a folder containing idle_front.png/walk_front.png/etc. or a single PNG sheet),
        falling back to assets/sprites/npcs/<npc_id>/, assets/sprites/npcs/default/,
        or a clean directional fallback surface.
        """
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        default_dir = os.path.join(base_dir, "assets", "sprites", "npcs", "default")
        id_dir = os.path.join(base_dir, "assets", "sprites", "npcs", self.npc_id)

        resolved_sprite_path: Optional[str] = None
        if self.sprite_path:
            if os.path.isabs(self.sprite_path) or os.path.exists(self.sprite_path):
                resolved_sprite_path = self.sprite_path
            else:
                resolved_sprite_path = os.path.join(base_dir, self.sprite_path)

        anim_files = [
            "idle_front", "idle_back", "idle_left", "idle_right",
            "walk_front", "walk_back", "walk_left", "walk_right",
        ]

        # Support a single standalone PNG sheet when sprite_path points directly to a file
        single_sheet_frames: Optional[List[pygame.Surface]] = None
        if resolved_sprite_path and os.path.isfile(resolved_sprite_path):
            single_sheet_frames = self._slice_sheet(resolved_sprite_path)

        for anim_name in anim_files:
            dir_hint = anim_name.split("_")[-1]
            if single_sheet_frames is not None:
                self.animations[anim_name] = list(single_sheet_frames)
                continue

            candidate_dirs = []
            if resolved_sprite_path and os.path.isdir(resolved_sprite_path):
                candidate_dirs.append(resolved_sprite_path)
            candidate_dirs.extend([id_dir, default_dir])

            loaded_frames: Optional[List[pygame.Surface]] = None
            for folder in candidate_dirs:
                sheet_path = os.path.join(folder, f"{anim_name}.png")
                loaded_frames = self._slice_sheet(sheet_path)
                if loaded_frames is not None:
                    break

            self.animations[anim_name] = (
                loaded_frames
                if loaded_frames is not None
                else [self._create_fallback_frame(dir_hint)]
            )

    def _create_fallback_frame(self, facing: str = "front") -> pygame.Surface:
        """Generates a clean directional placeholder sprite when PNGs are not yet authored."""
        surf = pygame.Surface((self.frame_width, self.frame_height), pygame.SRCALPHA)
        body_rect = pygame.Rect(6, 4, self.frame_width - 12, self.frame_height - 6)
        pygame.draw.rect(surf, (92, 164, 169), body_rect, border_radius=5)
        pygame.draw.rect(surf, (42, 78, 82), body_rect, width=1, border_radius=5)

        eye_color = (245, 242, 230)
        if facing == "front":
            pygame.draw.rect(surf, eye_color, (11, 12, 2, 3))
            pygame.draw.rect(surf, eye_color, (19, 12, 2, 3))
        elif facing == "left":
            pygame.draw.rect(surf, eye_color, (9, 12, 2, 3))
        elif facing == "right":
            pygame.draw.rect(surf, eye_color, (21, 12, 2, 3))

        return surf

    def sync_hitbox(self) -> None:
        """Syncs feet collision rectangle with active world position."""
        self.rect.width = self.hitbox_w
        self.rect.height = self.hitbox_h
        self.rect.x = int(self.pos.x + self.hitbox_offset_x)
        self.rect.y = int(self.pos.y + self.hitbox_offset_y)

    def face_towards(self, target_pos: pygame.math.Vector2) -> None:
        """Orients the NPC toward a world coordinate."""
        dx = target_pos.x - self.pos.x
        dy = target_pos.y - self.pos.y
        if abs(dx) > abs(dy):
            self.direction = "right" if dx >= 0 else "left"
        else:
            self.direction = "front" if dy >= 0 else "back"

    def move_with_collision(
        self,
        move_vec: pygame.math.Vector2,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> bool:
        """
        Moves the NPC along move_vec with axis-separated walkability and solid collision checks.
        Returns True if movement occurred on at least one axis.
        """
        if move_vec.length_squared() <= 0:
            self.is_moving = False
            return False

        norm_vec = move_vec.normalize()
        self.is_moving = True

        if abs(norm_vec.x) > abs(norm_vec.y):
            self.direction = "right" if norm_vec.x > 0 else "left"
        else:
            self.direction = "front" if norm_vec.y > 0 else "back"

        moved_any = False

        # Horizontal Step
        next_x = self.pos.x + norm_vec.x * self.speed * dt
        test_rect_x = pygame.Rect(
            int(next_x + self.hitbox_offset_x),
            int(self.pos.y + self.hitbox_offset_y),
            self.hitbox_w,
            self.hitbox_h,
        )
        can_move_x = True
        if is_point_walkable_fn:
            corners_x = [
                (test_rect_x.left, test_rect_x.top),
                (test_rect_x.right, test_rect_x.top),
                (test_rect_x.left, test_rect_x.bottom),
                (test_rect_x.right, test_rect_x.bottom),
            ]
            if not all(is_point_walkable_fn(pt) for pt in corners_x):
                can_move_x = False

        if can_move_x and solid_rects:
            for solid in solid_rects:
                if solid is not self.rect and test_rect_x.colliderect(solid):
                    can_move_x = False
                    break

        if can_move_x:
            self.pos.x = next_x
            moved_any = True

        # Vertical Step
        next_y = self.pos.y + norm_vec.y * self.speed * dt
        test_rect_y = pygame.Rect(
            int(self.pos.x + self.hitbox_offset_x),
            int(next_y + self.hitbox_offset_y),
            self.hitbox_w,
            self.hitbox_h,
        )
        can_move_y = True
        if is_point_walkable_fn:
            corners_y = [
                (test_rect_y.left, test_rect_y.top),
                (test_rect_y.right, test_rect_y.top),
                (test_rect_y.left, test_rect_y.bottom),
                (test_rect_y.right, test_rect_y.bottom),
            ]
            if not all(is_point_walkable_fn(pt) for pt in corners_y):
                can_move_y = False

        if can_move_y and solid_rects:
            for solid in solid_rects:
                if solid is not self.rect and test_rect_y.colliderect(solid):
                    can_move_y = False
                    break

        if can_move_y:
            self.pos.y = next_y
            moved_any = True

        self.sync_hitbox()
        if not moved_any:
            self.is_moving = False
        return moved_any

    def update(
        self,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> None:
        """Updates autonomous behavior and advances frame animation."""
        self.behavior.update(
            self,
            dt,
            is_point_walkable_fn=is_point_walkable_fn,
            solid_rects=solid_rects,
        )

        self.frame_index += self.animation_speed * dt
        if self.frame_index >= self.num_frames:
            self.frame_index -= self.num_frames

    def get_interaction_rect(self) -> pygame.Rect:
        """Returns a dynamic interaction zone centered around the NPC's live feet hitbox."""
        pad = int(self.interaction_radius // 2)
        return self.rect.inflate(pad * 2, pad * 2)

    def can_interact(self, probe_rect: pygame.Rect) -> bool:
        """Returns True if the player's hitbox overlaps this NPC's live interaction zone."""
        if not self.interactable:
            return False
        return self.get_interaction_rect().colliderect(probe_rect)

    def on_interact(self, player: Optional[Any] = None) -> Dict[str, Any]:
        """
        Invoked when the player interacts with this NPC via 'E'.
        Notifies active behavior and returns a structured payload for NPCMenuView.
        """
        self.behavior.on_interact(self, player=player)
        return {
            "npc_id": self.npc_id,
            "name": self.name,
            "title": self.title,
            "sprite_path": self.sprite_path,
            "splash_art_path": self.splash_art_path,
            "dialogue_root": self.dialogue_root,
            "dialogue_nodes": self.dialogue_nodes,
            "offered_projects": list(self.offered_projects),
            "offered_jobs": list(self.offered_jobs),
            "custom_actions": list(self.custom_actions),
        }

    def get_current_frame(self) -> pygame.Surface:
        state_prefix = "walk" if self.is_moving else "idle"
        anim_key = f"{state_prefix}_{self.direction}"
        frames = self.animations.get(anim_key, self.animations.get("idle_front", []))
        if not frames:
            return self._create_fallback_frame(self.direction)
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

    @staticmethod
    def _build_behavior(behavior_cfg: Dict[str, Any], default_x: float, default_y: float) -> NPCBehavior:
        behavior_type = str(behavior_cfg.get("type", "idle")).lower()
        face_player = bool(behavior_cfg.get("face_player_on_interact", True))

        if behavior_type == "patrol":
            raw_waypoints = behavior_cfg.get("waypoints", [])
            waypoints = [(float(pt[0]), float(pt[1])) for pt in raw_waypoints if len(pt) >= 2]
            return PatrolBehavior(
                waypoints=waypoints,
                wait_duration=float(behavior_cfg.get("wait_duration", 1.5)),
                loop=bool(behavior_cfg.get("loop", True)),
                face_player_on_interact=face_player,
            )

        if behavior_type == "scripted":
            commands: List[ScriptCommand] = []
            for step in behavior_cfg.get("commands", []):
                step_type = str(step.get("type", "")).lower()
                if step_type == "move_to":
                    commands.append(
                        MoveToCommand(
                            target_x=float(step.get("x", default_x)),
                            target_y=float(step.get("y", default_y)),
                        )
                    )
                elif step_type == "wait":
                    commands.append(WaitCommand(duration=float(step.get("duration", 1.0))))
                elif step_type == "face":
                    commands.append(FaceCommand(direction=str(step.get("direction", "front"))))
            return ScriptedBehavior(
                commands=commands,
                loop=bool(behavior_cfg.get("loop", False)),
                face_player_on_interact=face_player,
            )

        return IdleBehavior(face_player_on_interact=face_player)

    @classmethod
    def from_json(
        cls,
        json_path: str,
        map_stem: Optional[str] = None,
        x: Optional[float] = None,
        y: Optional[float] = None,
    ) -> Optional[NPC]:
        """
        Hydrates an NPC instance from a JSON file.
        If map_stem is provided, checks the JSON's 'placements' list for a matching map entry
        and returns None if this NPC does not inhabit that map.
        """
        with open(json_path, "r", encoding="utf-8") as handle:
            data = json.load(handle)

        placement: Dict[str, Any] = {}
        placements = data.get("placements")

        if isinstance(placements, list):
            if map_stem is not None:
                matched = next(
                    (
                        entry for entry in placements
                        if os.path.splitext(os.path.basename(str(entry.get("map", ""))))[0].lower()
                        == map_stem.lower()
                    ),
                    None,
                )
                if matched is None:
                    return None
                placement = matched
            elif placements:
                placement = placements[0]
        else:
            placement = data.get("default_spawn", {})

        spawn_x = float(x if x is not None else placement.get("x", 160.0))
        spawn_y = float(y if y is not None else placement.get("y", 120.0))
        direction = str(placement.get("direction", data.get("direction", "front")))

        behavior_cfg = placement.get("behavior", data.get("behavior", {}))
        behavior = cls._build_behavior(behavior_cfg, spawn_x, spawn_y)

        return cls(
            npc_id=str(data.get("npc_id", os.path.splitext(os.path.basename(json_path))[0])),
            name=str(data.get("name", "NPC")),
            title=str(data.get("title", "")),
            x=spawn_x,
            y=spawn_y,
            speed=float(data.get("speed", 65.0)),
            direction=direction,
            sprite_path=placement.get("sprite_path", data.get("sprite_path")),
            splash_art_path=placement.get("splash_art_path", data.get("splash_art_path")),
            behavior=behavior,
            dialogue_root=str(data.get("dialogue_root", "greeting")),
            dialogue_nodes=data.get("dialogue_nodes", {}),
            offered_projects=data.get("offered_projects", []),
            offered_jobs=data.get("offered_jobs", []),
            custom_actions=data.get("custom_actions", []),
            interactable=bool(data.get("interactable", True)),
            interaction_radius=float(data.get("interaction_radius", 28.0)),
        )

    @classmethod
    def load_for_map(cls, map_path: str, npcs_dir: str = "data/npcs") -> List[NPC]:
        """Scans npcs_dir and instantiates all NPCs configured to inhabit map_path."""
        map_stem = os.path.splitext(os.path.basename(map_path))[0]
        base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        resolved_dir = (
            npcs_dir
            if os.path.isabs(npcs_dir) or os.path.exists(npcs_dir)
            else os.path.join(base_dir, npcs_dir)
        )

        if not os.path.isdir(resolved_dir):
            return []

        spawned: List[NPC] = []
        for filename in sorted(os.listdir(resolved_dir)):
            if not filename.endswith(".json"):
                continue
            full_path = os.path.join(resolved_dir, filename)
            try:
                npc = cls.from_json(full_path, map_stem=map_stem)
                if npc is not None:
                    spawned.append(npc)
            except Exception as exc:
                print(f"[NPC Warning] Failed loading NPC JSON '{full_path}': {exc}")

        return spawned