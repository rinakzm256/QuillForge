"""Interactive NPC entity with feet-anchored collision, sprite slicing, and JSON map hydration."""

from __future__ import annotations

import json
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

import pygame

from game.entities.npc_behaviors import (
    IdleBehavior,
    NPCBehavior,
    build_npc_behavior,
)

__all__ = ["NPC"]


class NPC:
    """Object-oriented NPC entity with feet-anchored collision, 4-frame directional
    sprite slicing, Y-sorting, pluggable behaviors, and JSON map placement.
    """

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
    ) -> None:
        self.npc_id: str = npc_id
        self.name: str = name
        self.title: str = title
        self.pos = pygame.math.Vector2(x, y)
        self.base_speed: float = speed
        self.speed: float = speed

        # Native Frame Dimensions (updated dynamically during sprite load)
        self.frame_width: int = 32
        self.frame_height: int = 32
        self.num_frames: int = 4

        # Feet-Anchored Hitbox Dimensions (matches Player contract)
        self.hitbox_w: int = 20
        self.hitbox_h: int = 20

        # Direction & Animation Control
        self.direction: str = (
            direction if direction in ("front", "back", "left", "right") else "front"
        )
        self.is_moving: bool = False
        self.frame_index: float = 0.0
        self.base_animation_speed: float = 4.5
        self.animation_speed: float = 4.5

        # Sprite, Splash & Dialogue Metadata
        self.sprite_path: Optional[str] = sprite_path
        self.splash_art_path: Optional[str] = splash_art_path
        self.dialogue_root: str = dialogue_root
        self.dialogue_nodes: Dict[str, Any] = dialogue_nodes or {}
        self.offered_projects: List[str] = (
            list(offered_projects) if offered_projects else []
        )
        self.offered_jobs: List[str] = list(offered_jobs) if offered_jobs else []
        self.custom_actions: List[Dict[str, Any]] = (
            list(custom_actions) if custom_actions else []
        )
        self.interactable: bool = interactable
        self.interaction_radius: float = interaction_radius

        # Pluggable Movement / Scripting Strategy
        self.behavior: NPCBehavior = (
            behavior if behavior is not None else IdleBehavior()
        )

        # Load Sprites & Initialize Hitbox
        self.animations: Dict[str, List[pygame.Surface]] = {}
        self._load_sprites()

        self.rect = pygame.Rect(0, 0, self.hitbox_w, self.hitbox_h)
        self.sync_hitbox()

    @staticmethod
    def _resolve_repo_root() -> Path:
        """Resolves bundled root in PyInstaller or ``<repo_root>`` from ``game/entities/npc.py``."""
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            return Path(meipass)
        return Path(__file__).resolve().parents[2]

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
        return int(self.rect.bottom)

    def _slice_sheet(self, sheet_path: Path) -> Optional[List[pygame.Surface]]:
        """Loads and slices a horizontal 4-frame sprite strip from disk."""
        if not sheet_path.is_file():
            return None
        try:
            sheet = pygame.image.load(str(sheet_path)).convert_alpha()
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
            frames: List[pygame.Surface] = []
            for idx in range(count):
                frame_surf = pygame.Surface((frame_w, frame_h), pygame.SRCALPHA)
                src_rect = pygame.Rect(idx * frame_w, 0, frame_w, frame_h)
                frame_surf.blit(sheet, (0, 0), area=src_rect)
                frames.append(frame_surf)
            return frames
        except Exception as exc:
            print(f"[NPC Warning] Failed loading '{sheet_path}': {exc}")
            return None

    def _load_sprites(self) -> None:
        """Resolves and slices directional sprite sheets for this NPC."""
        repo_root = self._resolve_repo_root()
        default_dir = repo_root / "assets" / "sprites" / "npcs" / "default"
        id_dir = repo_root / "assets" / "sprites" / "npcs" / self.npc_id

        resolved_sprite_path: Optional[Path] = None
        if self.sprite_path:
            candidate = Path(self.sprite_path)
            if candidate.is_absolute() or candidate.exists():
                resolved_sprite_path = candidate
            else:
                resolved_sprite_path = repo_root / candidate

        single_sheet_frames: Optional[List[pygame.Surface]] = None
        if resolved_sprite_path is not None and resolved_sprite_path.is_file():
            single_sheet_frames = self._slice_sheet(resolved_sprite_path)

        for anim_name in self.ANIMATION_NAMES:
            dir_hint = anim_name.split("_")[-1]
            if single_sheet_frames is not None:
                self.animations[anim_name] = list(single_sheet_frames)
                continue

            candidate_dirs: List[Path] = []
            if resolved_sprite_path is not None and resolved_sprite_path.is_dir():
                candidate_dirs.append(resolved_sprite_path)
            candidate_dirs.extend([id_dir, default_dir])

            loaded_frames: Optional[List[pygame.Surface]] = None
            for folder in candidate_dirs:
                sheet_path = folder / f"{anim_name}.png"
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
                if solid is not self.rect and candidate_rect.colliderect(solid):
                    return False

        return True

    def move_with_collision(
        self,
        move_vec: pygame.math.Vector2,
        dt: float,
        is_point_walkable_fn: Optional[Callable[[Tuple[float, float]], bool]] = None,
        solid_rects: Optional[List[pygame.Rect]] = None,
    ) -> bool:
        """Moves the NPC along ``move_vec`` with axis-separated walkability and solid checks.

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
        if self._can_occupy_rect(test_rect_x, solid_rects, is_point_walkable_fn):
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
        if self._can_occupy_rect(test_rect_y, solid_rects, is_point_walkable_fn):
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
        """Invoked when the player interacts with this NPC via 'E'.

        Notifies the active behavior and returns a structured payload for ``NPCMenuSession``.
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
        """Returns the active directional idle or walk sprite frame."""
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
        camera_offset: Optional[pygame.math.Vector2] = None,
    ) -> None:
        """Blits the active NPC sprite frame onto ``surface`` adjusted by ``camera_offset``."""
        ox = int(camera_offset.x) if camera_offset else 0
        oy = int(camera_offset.y) if camera_offset else 0

        frame = self.get_current_frame()
        render_pos = (int(self.pos.x - ox), int(self.pos.y - oy))
        surface.blit(frame, render_pos)

    @staticmethod
    def _build_behavior(
        behavior_cfg: Dict[str, Any], default_x: float, default_y: float
    ) -> NPCBehavior:
        """Backwards-compatible delegate to :func:`build_npc_behavior`."""
        return build_npc_behavior(behavior_cfg, default_x, default_y)

    @classmethod
    def from_json(
        cls,
        json_path: str | Path,
        map_stem: Optional[str] = None,
        x: Optional[float] = None,
        y: Optional[float] = None,
    ) -> Optional[NPC]:
        """Hydrates an NPC instance from a JSON file.

        If ``map_stem`` is provided, checks the JSON's ``placements`` list for a matching
        map entry and returns ``None`` if this NPC does not inhabit that map.
        """
        path = Path(json_path)
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)

        placement: Dict[str, Any] = {}
        placements = data.get("placements")

        if isinstance(placements, list):
            if map_stem is not None:
                matched = next(
                    (
                        entry
                        for entry in placements
                        if Path(str(entry.get("map", ""))).stem.lower()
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
        behavior = build_npc_behavior(behavior_cfg, spawn_x, spawn_y)

        return cls(
            npc_id=str(data.get("npc_id", path.stem)),
            name=str(data.get("name", "NPC")),
            title=str(data.get("title", "")),
            x=spawn_x,
            y=spawn_y,
            speed=float(data.get("speed", 65.0)),
            direction=direction,
            sprite_path=placement.get("sprite_path", data.get("sprite_path")),
            splash_art_path=placement.get(
                "splash_art_path", data.get("splash_art_path")
            ),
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
    def load_for_map(
        cls, map_path: str | Path, npcs_dir: str | Path = "data/npcs"
    ) -> List[NPC]:
        """Scans ``npcs_dir`` and instantiates all NPCs configured to inhabit ``map_path``."""
        map_stem = Path(map_path).stem
        repo_root = cls._resolve_repo_root()
        candidate_dir = Path(npcs_dir)
        resolved_dir = (
            candidate_dir
            if candidate_dir.is_absolute() or candidate_dir.exists()
            else repo_root / candidate_dir
        )

        if not resolved_dir.is_dir():
            return []

        spawned: List[NPC] = []
        for full_path in sorted(resolved_dir.glob("*.json")):
            try:
                npc = cls.from_json(full_path, map_stem=map_stem)
                if npc is not None:
                    spawned.append(npc)
            except Exception as exc:
                print(f"[NPC Warning] Failed loading NPC JSON '{full_path}': {exc}")

        return spawned