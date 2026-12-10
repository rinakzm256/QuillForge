"""Polymorphic command steps for sequential NPC scripting."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, List, Optional, Tuple

import pygame

if TYPE_CHECKING:
    from game.entities.npc import NPC

__all__ = [
    "ScriptCommand",
    "MoveToCommand",
    "WaitCommand",
    "FaceCommand",
    "CallbackCommand",
]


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