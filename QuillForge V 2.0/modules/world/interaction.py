from __future__ import annotations
import os
from typing import Any, List, Optional, Sequence
import pygame


class TriggerZone:
    def __init__(
        self,
        rect: pygame.Rect,
        obj_type: str,
        action: str,
        properties: dict,
    ):
        self.rect = rect
        self.type = obj_type
        self.action = action
        self.properties = properties


class InteractionSystem:
    """Manages map trigger zones, NPC interactions, EventBus dispatch, and floating [E] prompts."""

    def __init__(
        self,
        triggers: List[TriggerZone],
        event_bus: Optional[Any] = None,
        prompt_scale: float = 0.5,
        prompt_fps: float = 2.0,
        prompt_offset_y: int = 5,
    ):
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
        """Loads and slices the 2-frame vertical keypress sprite sheet."""
        base_dir = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        candidates = [
            os.path.join(base_dir, "assets", "ui", "elements", "keypress.png"),
            os.path.join("assets", "ui", "elements", "keypress.png"),
        ]

        sheet: Optional[pygame.Surface] = None
        for path in candidates:
            if os.path.exists(path):
                try:
                    sheet = pygame.image.load(path).convert_alpha()
                    break
                except Exception as e:
                    print(f"[InteractionSystem Warning] Failed to load '{path}': {e}")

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
                scaled_frame = pygame.transform.scale(raw_frame, (scaled_w, scaled_h))
                frames.append(scaled_frame)
        else:
            for pressed in (False, True):
                fb = pygame.Surface((12, 13), pygame.SRCALPHA)
                y_shift = 1 if pressed else 0
                pygame.draw.rect(fb, (165, 165, 155), (0, y_shift, 12, 12), border_radius=2)
                pygame.draw.rect(fb, (40, 35, 45), (0, y_shift, 12, 12), width=1, border_radius=2)
                frames.append(fb)

        self._prompt_frames = frames

    def has_active_interactable(
        self,
        player: Optional[Any],
        npcs: Sequence[Any],
    ) -> bool:
        if not player or not hasattr(player, "rect"):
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
        if not player:
            return

        player_rect = player.rect if hasattr(player, "rect") else player

        # 1. Check dynamic NPC interaction zones first
        for npc in npcs:
            if npc.can_interact(player_rect):
                payload = npc.on_interact(player=player)
                if self.event_bus:
                    self.event_bus.emit(
                        "INTERACTION_TRIGGERED",
                        action="open_npc_menu",
                        target_type="npc",
                        properties=payload,
                    )
                    self.event_bus.emit("OPEN_NPC_MENU", npc=npc, **payload)
                return

        # 2. Check static map triggers
        for trigger in self.triggers:
            if player_rect.colliderect(trigger.rect):
                self.dispatch_trigger(trigger)
                break

    def dispatch_trigger(self, trigger: TriggerZone) -> None:
        if not self.event_bus or not trigger.action:
            return

        self.event_bus.emit(
            "INTERACTION_TRIGGERED",
            action=trigger.action,
            target_type=trigger.type,
            properties=trigger.properties,
        )
        self.event_bus.emit(trigger.action.upper(), **trigger.properties)

    def render_prompt(
        self,
        surface: pygame.Surface,
        player: Optional[Any],
        ox: int,
        oy: int,
    ) -> None:
        """Draws the animated [E] keycap above the player's head."""
        if not self._show_interact_prompt or not player or not self._prompt_frames:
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