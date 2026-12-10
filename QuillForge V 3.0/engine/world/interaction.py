"""World trigger zones, NPC interaction dispatch, and animated [E] key prompts."""

from __future__ import annotations

import os
from typing import Any, List, Optional, Sequence

import pygame

from engine.entity_factory import (
    InteractionTriggered,
    TriggerZone,
    WorldActionTriggered,
)
from engine.event_bus import EventBus


class InteractionSystem:
    """Tracks nearby interactables, renders floating prompts, and emits action events."""

    def __init__(
        self,
        triggers: List[TriggerZone],
        event_bus: Optional[EventBus] = None,
        prompt_scale: float = 0.5,
        prompt_fps: float = 2.0,
        prompt_offset_y: int = 5,
    ) -> None:
        self.triggers = triggers
        self.event_bus = event_bus
        self.prompt_scale = prompt_scale
        self.prompt_fps = prompt_fps
        self.prompt_offset_y = prompt_offset_y

        self._prompt_frames: List[pygame.Surface] = []
        self._prompt_timer: float = 0.0
        self._show_interact_prompt: bool = False
        self._load_prompt_frames()

    def _load_prompt_frames(self) -> None:
        """Loads and slices the 2-frame vertical keypress sprite sheet, or builds a fallback."""
        project_root = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        candidates = (
            os.path.join(project_root, "assets", "ui", "elements", "keypress.png"),
            os.path.join("assets", "ui", "elements", "keypress.png"),
        )

        sheet: Optional[pygame.Surface] = None
        for path in candidates:
            if os.path.exists(path):
                try:
                    sheet = pygame.image.load(path).convert_alpha()
                    break
                except Exception as exc:
                    print(f"[InteractionSystem] Failed to load '{path}': {exc}")

        frames: List[pygame.Surface] = []
        if sheet is not None:
            sheet_w = sheet.get_width()
            sheet_h = sheet.get_height()
            num_frames = 2
            frame_w = sheet_w
            frame_h = max(1, sheet_h // num_frames)

            scaled_w = max(1, int(round(frame_w * self.prompt_scale)))
            scaled_h = max(1, int(round(frame_h * self.prompt_scale)))

            for i in range(num_frames):
                src_rect = pygame.Rect(0, i * frame_h, frame_w, frame_h)
                raw_frame = pygame.Surface((frame_w, frame_h), pygame.SRCALPHA)
                raw_frame.blit(sheet, (0, 0), area=src_rect)
                frames.append(pygame.transform.scale(raw_frame, (scaled_w, scaled_h)))
        else:
            for pressed in (False, True):
                fallback = pygame.Surface((12, 13), pygame.SRCALPHA)
                y_shift = 1 if pressed else 0
                pygame.draw.rect(
                    fallback, (165, 165, 155), (0, y_shift, 12, 12), border_radius=2
                )
                pygame.draw.rect(
                    fallback, (40, 35, 45), (0, y_shift, 12, 12), width=1, border_radius=2
                )
                frames.append(fallback)

        self._prompt_frames = frames

    def has_active_interactable(
        self,
        player: Optional[Any],
        npcs: Sequence[Any],
    ) -> bool:
        """Returns True if the player is within range of an NPC or actionable trigger."""
        if player is None or not hasattr(player, "rect"):
            return False

        player_rect = player.rect
        for npc in npcs:
            if npc.can_interact(player_rect):
                return True

        for trigger in self.triggers:
            if trigger.action and str(trigger.action).strip():
                if player_rect.colliderect(trigger.rect):
                    return True

        return False

    def update(
        self,
        dt: float,
        player: Optional[Any],
        npcs: Sequence[Any],
    ) -> None:
        """Updates floating prompt visibility and animation timing."""
        if self.has_active_interactable(player, npcs):
            self._show_interact_prompt = True
            self._prompt_timer += dt
        else:
            self._show_interact_prompt = False
            self._prompt_timer = 0.0

    def interact(
        self,
        player: Optional[Any],
        npcs: Sequence[Any],
    ) -> None:
        """Interacts with the first nearby NPC, or else the first overlapping trigger."""
        if player is None:
            return

        player_rect = player.rect if hasattr(player, "rect") else player

        # Prioritize NPC conversations over static map triggers.
        for npc in npcs:
            if npc.can_interact(player_rect):
                payload = dict(npc.on_interact(player=player) or {})
                if self.event_bus is not None:
                    self.event_bus.emit(
                        InteractionTriggered(
                            action="OPEN_NPC_MENU",
                            target_type="npc",
                            properties=payload,
                        )
                    )
                    menu_props = {"npc": npc, **payload}
                    self.event_bus.emit(
                        WorldActionTriggered(
                            action="OPEN_NPC_MENU",
                            target_type="npc",
                            properties=menu_props,
                        )
                    )
                return

        for trigger in self.triggers:
            if player_rect.colliderect(trigger.rect):
                self.dispatch_trigger(trigger)
                break

    def dispatch_trigger(self, trigger: TriggerZone) -> None:
        """Broadcasts the trigger's action event through EventBus."""
        if self.event_bus is None or not trigger.action:
            return

        normalized_action = trigger.action.upper()
        payload = dict(trigger.properties)

        self.event_bus.emit(
            InteractionTriggered(
                action=normalized_action,
                target_type=trigger.type,
                properties=payload,
            )
        )
        self.event_bus.emit(
            WorldActionTriggered(
                action=normalized_action,
                target_type=trigger.type,
                properties=payload,
            )
        )

    def render_prompt(
        self,
        surface: pygame.Surface,
        player: Optional[Any],
        ox: int,
        oy: int,
    ) -> None:
        """Draws the animated [E] key prompt centered above the player's head."""
        if not self._show_interact_prompt or player is None or not self._prompt_frames:
            return

        frame_idx = int(self._prompt_timer * self.prompt_fps) % len(self._prompt_frames)
        prompt_surf = self._prompt_frames[frame_idx]

        if hasattr(player, "pos"):
            sprite_w = getattr(
                player,
                "frame_width",
                player.rect.width if hasattr(player, "rect") else 32,
            )
            head_center_x = float(player.pos.x) + (sprite_w / 2.0)
            head_top_y = float(player.pos.y)
        elif hasattr(player, "rect"):
            head_center_x = float(player.rect.centerx)
            head_top_y = float(player.rect.top)
        else:
            return

        draw_x = int(round(head_center_x - (prompt_surf.get_width() / 2.0) - ox))
        draw_y = int(round(head_top_y - self.prompt_offset_y - prompt_surf.get_height() - oy))
        surface.blit(prompt_surf, (draw_x, draw_y))