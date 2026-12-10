"""Top-level modal orchestrator coordinating NPC session, layout, assets, and input."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional, Tuple

import pygame

from domain.npc import NPCMenuSession
from engine.entity_factory import WorldActionTriggered
from game.overlays.npc_menu.assets import NPCMenuAssetManager
from game.overlays.npc_menu.layout import NPCMenuLayoutEngine
from game.overlays.npc_menu.renderer import NPCMenuRenderer

__all__ = ["NPCMenuOpened", "NPCMenuClosed", "NPCMenuView"]


@dataclass(frozen=True)
class NPCMenuOpened:
    """Domain/UI event emitted when the NPC interaction modal opens."""

    npc_id: str


@dataclass(frozen=True)
class NPCMenuClosed:
    """Domain/UI event emitted when the NPC interaction modal closes."""

    npc_id: str


class NPCMenuView:
    """Thin top-level modal orchestrator coordinating NPC session, layout, assets, and input."""

    def __init__(self, event_bus: Optional[Any] = None, save_manager: Optional[Any] = None) -> None:
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.is_open: bool = False
        self.active_npc: Optional[Any] = None

        self.assets = NPCMenuAssetManager()
        self.layout_engine = NPCMenuLayoutEngine()
        self.renderer = NPCMenuRenderer(self.layout_engine)
        self.session = NPCMenuSession(
            event_bus=event_bus,
            save_manager=save_manager,
            on_close_callback=self.close,
        )
        self._current_splash: Optional[pygame.Surface] = None

        self._subscribe_events()

    def _subscribe_events(self) -> None:
        """Subscribes to typed world interaction events on the central EventBus."""
        if self.event_bus is None or not hasattr(self.event_bus, "subscribe"):
            return
        self.event_bus.subscribe(WorldActionTriggered, self._on_world_action)

    def _on_world_action(self, event: WorldActionTriggered) -> None:
        """Handles ``OPEN_NPC_MENU`` and ``CLOSE_NPC_MENU`` world trigger actions."""
        action = str(getattr(event, "action", "")).upper()
        if action == "OPEN_NPC_MENU":
            props: Dict[str, Any] = dict(getattr(event, "properties", {}) or {})
            npc = props.pop("npc", None)
            self.open(npc=npc, **props)
        elif action == "CLOSE_NPC_MENU":
            self.close()

    def open(self, npc: Optional[Any] = None, **kwargs: Any) -> None:
        """Opens the modal for an NPC entity or unpacked payload dictionary."""
        self.active_npc = npc
        self.session.event_bus = self.event_bus
        self.session.save_manager = self.save_manager
        self.session.load_npc(npc=npc, **kwargs)
        self.assets.reset_animation()
        self._current_splash = self.assets.resolve_splash_art(
            npc_id=self.session.npc_id,
            npc_name=self.session.npc_name,
            splash_art_path=self.session.splash_art_path,
        )
        self.is_open = True

        if self.event_bus is not None and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(NPCMenuOpened(npc_id=self.session.npc_id))

    def close(self) -> None:
        """Closes the NPC interaction modal and resets transient selection state."""
        if not self.is_open:
            return
        self.is_open = False
        self.active_npc = None
        self.session.active_project_id = None
        self.session.active_special_job_id = None
        self.session.status_banner = ""
        if self.event_bus is not None and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(NPCMenuClosed(npc_id=self.session.npc_id))

    def update(self, dt: float) -> None:
        """Advances the 30 FPS one-shot backdrop and bottom-up entrance animation."""
        if not self.is_open:
            return
        self.assets.update(dt)

    def _compute_current_layout(self, surface: pygame.Surface) -> Dict[str, Any]:
        return self.layout_engine.compute_layout(
            surface=surface,
            bg_aspect=self.assets.aspect_ratio,
            entrance_progress=self.assets.get_entrance_progress(),
        )

    def process_event(
        self,
        event: pygame.event.Event,
        mouse_pos: Tuple[int, int] = (0, 0),
        surface: Optional[pygame.Surface] = None,
    ) -> bool:
        """Processes modal input when open, returning True to block lower world layers."""
        if not self.is_open:
            return False

        mx, my = mouse_pos
        target_surf = surface if surface is not None else pygame.display.get_surface()
        if target_surf is None:
            target_surf = pygame.Surface((1280, 720))

        layout = self._compute_current_layout(target_surf)
        body_rect: pygame.Rect = layout["body"]
        options_rect: pygame.Rect = layout["options"]
        ready_for_selection = layout["progress"] >= 0.95
        options = self.session.options

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
                return True
            if not ready_for_selection:
                return True
            if event.key in (pygame.K_UP, pygame.K_w) and options:
                self.session.selected_option_idx = (self.session.selected_option_idx - 1) % len(options)
                return True
            if event.key in (pygame.K_DOWN, pygame.K_s) and options:
                self.session.selected_option_idx = (self.session.selected_option_idx + 1) % len(options)
                return True
            if pygame.K_1 <= event.key <= pygame.K_9 and options:
                num_idx = event.key - pygame.K_1
                if 0 <= num_idx < len(options):
                    self.session.selected_option_idx = num_idx
                    chosen = options[num_idx]
                    if chosen.enabled:
                        chosen.execute(self.session)
                return True
            if event.key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_e) and options:
                chosen = options[self.session.selected_option_idx]
                if chosen.enabled:
                    chosen.execute(self.session)
                return True

        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                if layout["close_btn"].collidepoint(mx, my):
                    self.close()
                    return True

                if ready_for_selection and options_rect.collidepoint(mx, my):
                    for idx, opt in enumerate(options):
                        card_rect = self.layout_engine.get_option_card_rect(
                            layout, idx, self.session.options_scroll_offset, item_h=38
                        )
                        if card_rect.collidepoint(mx, my):
                            self.session.selected_option_idx = idx
                            if opt.enabled:
                                opt.execute(self.session)
                            return True

            elif event.button == 4:
                if body_rect.collidepoint(mx, my):
                    self.session.text_scroll_offset = max(0, self.session.text_scroll_offset - 20)
                else:
                    self.session.options_scroll_offset = max(0, self.session.options_scroll_offset - 24)
                return True

            elif event.button == 5:
                if body_rect.collidepoint(mx, my):
                    self.session.text_scroll_offset += 20
                else:
                    self.session.options_scroll_offset += 24
                return True

        elif event.type == pygame.MOUSEWHEEL:
            if body_rect.collidepoint(mx, my):
                self.session.text_scroll_offset = max(
                    0, self.session.text_scroll_offset - (event.y * 20)
                )
            else:
                self.session.options_scroll_offset = max(
                    0, self.session.options_scroll_offset - (event.y * 24)
                )
            return True

        return True

    def render(self, surface: pygame.Surface, virtual_mouse_pos: Tuple[int, int] = (0, 0)) -> None:
        """Renders the NPC modal overlay onto the target display surface."""
        if not self.is_open:
            return

        layout = self._compute_current_layout(surface)
        if self._current_splash is None:
            self._current_splash = self.assets.resolve_splash_art(
                npc_id=self.session.npc_id,
                npc_name=self.session.npc_name,
                splash_art_path=self.session.splash_art_path,
            )

        self.renderer.render(
            surface=surface,
            layout=layout,
            session=self.session,
            backdrop_frame=self.assets.get_current_backdrop_frame(),
            splash_surface=self._current_splash,
            virtual_mouse_pos=virtual_mouse_pos,
        )