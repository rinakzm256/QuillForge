"""Strategy pattern behaviors governing autonomous NPC movement and interaction hooks."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Callable, Dict, List, Optional, Tuple

import pygame

from game.entities.npc_commands import (
    FaceCommand,
    MoveToCommand,
    ScriptCommand,
    WaitCommand,
)

if TYPE_CHECKING:
    from game.entities.npc import NPC

__all__ = [
    "NPCBehavior",
    "IdleBehavior",
    "PatrolBehavior",
    "ScriptedBehavior",
    "build_npc_behavior",
]


class NPCBehavior(ABC):
    """Abstract base strategy governing NPC autonomous movement and interaction hooks."""

    def __init__(self, face_player_on_interact: bool = True) -> None:
        self.face_player_on_interact: bool = face_player_on_interact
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
    ) -> None:
        super().__init__(face_player_on_interact=face_player_on_interact)
        self.waypoints: List[pygame.math.Vector2] = [
            pygame.math.Vector2(wx, wy) for wx, wy in waypoints
        ]
        self.wait_duration: float = wait_duration
        self.loop: bool = loop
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
    ) -> None:
        super().__init__(face_player_on_interact=face_player_on_interact)
        self.commands: List[ScriptCommand] = list(commands)
        self.loop: bool = loop
        self.current_index: int = 0
        self._started_current: bool = False
        self.finished: bool = False

    def set_commands(self, commands: List[ScriptCommand], loop: bool = False) -> None:
        """Replaces the active command queue and resets execution state."""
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


def build_npc_behavior(
    behavior_cfg: Dict[str, Any],
    default_x: float,
    default_y: float,
) -> NPCBehavior:
    """Hydrates an ``NPCBehavior`` strategy from a JSON placement or NPC config block."""
    behavior_type = str(behavior_cfg.get("type", "idle")).lower()
    face_player = bool(behavior_cfg.get("face_player_on_interact", True))

    if behavior_type == "patrol":
        raw_waypoints = behavior_cfg.get("waypoints", [])
        waypoints = [
            (float(pt[0]), float(pt[1])) for pt in raw_waypoints if len(pt) >= 2
        ]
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
                commands.append(
                    WaitCommand(duration=float(step.get("duration", 1.0)))
                )
            elif step_type == "face":
                commands.append(
                    FaceCommand(direction=str(step.get("direction", "front")))
                )
        return ScriptedBehavior(
            commands=commands,
            loop=bool(behavior_cfg.get("loop", False)),
            face_player_on_interact=face_player,
        )

    return IdleBehavior(face_player_on_interact=face_player)