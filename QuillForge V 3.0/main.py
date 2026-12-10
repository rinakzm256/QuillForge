"""Application entry point and top-level game loop for QuillForge 3.0."""

from __future__ import annotations

import sys
from typing import Any, Optional

import pygame

from domain.persistence import SaveManager
from engine.debug_manager import DebugManager
from engine.entity_factory import WorldActionTriggered
from engine.event_bus import EventBus
from engine.viewport import ViewportManager
from engine.world.world_engine import WorldEngine
from game.entities.npc import NPC
from game.entities.player import Player
from game.overlays.bookshelf_view import BookshelfView
from game.overlays.npc_menu import NPCMenuView
from game.overlays.pause_menu import PauseMenuView
from game.overlays.title_screen import TitleScreenView
from game.terminal import TerminalOS
from ui_core.frame_context import VIRTUAL_HEIGHT, VIRTUAL_WIDTH, FrameContext
from ui_core.overlay_manager import OverlayManager


def _build_session_runtime(
    slot_name: str,
    reset_slot: bool = False,
) -> tuple[
    EventBus,
    SaveManager,
    DebugManager,
    OverlayManager,
    WorldEngine,
    TerminalOS,
    BookshelfView,
    NPCMenuView,
    PauseMenuView,
]:
    """Instantiates an isolated EventBus, SaveManager, WorldEngine, and UI suite for a slot."""
    event_bus = EventBus()
    save_manager = SaveManager(slot_name=slot_name, event_bus=event_bus)
    if reset_slot:
        save_manager.reset_current_slot()

    debug_manager = DebugManager(
        event_bus=event_bus,
        save_manager=save_manager,
        game_state=save_manager.state,
    )
    overlay_manager = OverlayManager()

    player = Player(x=120, y=140, speed=110)
    world_engine = WorldEngine(
        event_bus=event_bus,
        map_path="assets/maps/bedroom_player.tmx",
        player=player,
        npc_loader=NPC.load_for_map,
    )

    terminal_os = TerminalOS(
        event_bus=event_bus,
        save_manager=save_manager,
        overlay_manager=overlay_manager,
        width=VIRTUAL_WIDTH,
        height=VIRTUAL_HEIGHT,
    )

    bookshelf_view = BookshelfView(
        event_bus=event_bus,
        save_manager=save_manager,
    )

    npc_menu_view = NPCMenuView(
        event_bus=event_bus,
        save_manager=save_manager,
    )

    pause_menu_view = PauseMenuView(
        event_bus=event_bus,
        save_manager=save_manager,
    )

    def on_terminal_opened(**kwargs: Any) -> None:
        pygame.key.start_text_input()

    def on_terminal_closed(**kwargs: Any) -> None:
        pygame.key.stop_text_input()

    def on_world_action(event: WorldActionTriggered) -> None:
        if event.action.upper() == "OPEN_TERMINAL":
            pygame.key.start_text_input()

    event_bus.subscribe("TERMINAL_OPENED", on_terminal_opened)
    event_bus.subscribe("TERMINAL_CLOSED", on_terminal_closed)
    event_bus.subscribe(WorldActionTriggered, on_world_action)

    return (
        event_bus,
        save_manager,
        debug_manager,
        overlay_manager,
        world_engine,
        terminal_os,
        bookshelf_view,
        npc_menu_view,
        pause_menu_view,
    )


def main() -> None:
    pygame.init()

    # 1. Base Window & Resolution Setup
    window_width, window_height = 1280, 720
    flags = pygame.RESIZABLE
    screen = pygame.display.set_mode((window_width, window_height), flags)
    pygame.display.set_caption("QuillForge")
    clock = pygame.time.Clock()

    viewport = ViewportManager(
        display_width=window_width, display_height=window_height
    )

    # 2. Title Screen Navigation Bus & Initial Runtime
    title_bus = EventBus()
    title_screen = TitleScreenView(event_bus=title_bus)

    (
        event_bus,
        save_manager,
        debug_manager,
        overlay_manager,
        world_engine,
        terminal_os,
        bookshelf_view,
        npc_menu_view,
        pause_menu_view,
    ) = _build_session_runtime(slot_name="save_slot_1", reset_slot=False)

    def _bind_return_to_title(bus: EventBus) -> None:
        def on_return_to_title(
            payload: Optional[dict[str, Any]] = None, **kwargs: Any
        ) -> None:
            pygame.key.stop_text_input()
            title_screen.open(mode="MAIN")

        bus.subscribe("RETURN_TO_TITLE", on_return_to_title)

    _bind_return_to_title(event_bus)

    def _activate_slot(slot_name: str, reset_slot: bool) -> None:
        nonlocal event_bus, save_manager, debug_manager, overlay_manager
        nonlocal world_engine, terminal_os, bookshelf_view, npc_menu_view
        nonlocal pause_menu_view
        (
            event_bus,
            save_manager,
            debug_manager,
            overlay_manager,
            world_engine,
            terminal_os,
            bookshelf_view,
            npc_menu_view,
            pause_menu_view,
        ) = _build_session_runtime(slot_name=slot_name, reset_slot=reset_slot)
        _bind_return_to_title(event_bus)

    def on_start_new_game(
        payload: Optional[dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        data = payload if isinstance(payload, dict) else kwargs
        slot_name = str(data.get("slot_name") or "save_slot_1")
        _activate_slot(slot_name=slot_name, reset_slot=True)

    def on_load_save_slot(
        payload: Optional[dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        data = payload if isinstance(payload, dict) else kwargs
        slot_name = str(data.get("slot_name") or "save_slot_1")
        _activate_slot(slot_name=slot_name, reset_slot=False)

    def on_start_freewrite(
        payload: Optional[dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        terminal_os.open_freewrite()
        pygame.key.start_text_input()

    title_bus.subscribe("START_NEW_GAME", on_start_new_game)
    title_bus.subscribe("LOAD_SAVE_SLOT", on_load_save_slot)
    title_bus.subscribe("START_FREEWRITE", on_start_freewrite)

    # 3. Main Game Loop
    running = True
    is_fullscreen = False

    while running:
        dt = clock.tick(60) / 1000.0
        terminal_active = terminal_os.is_open
        active_surface = (
            terminal_os.surface if terminal_active else world_engine.surface
        )

        screen_mouse_pos = pygame.mouse.get_pos()
        virtual_mouse_pos = viewport.screen_to_virtual_pos(
            screen_mouse_pos, active_surface.get_size()
        )

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.VIDEORESIZE:
                if not is_fullscreen:
                    window_width, window_height = event.w, event.h
                    screen = pygame.display.set_mode(
                        (window_width, window_height), pygame.RESIZABLE
                    )
                    viewport.update_display_size(window_width, window_height)

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F11 or (
                    event.key == pygame.K_RETURN and (event.mod & pygame.KMOD_ALT)
                ):
                    is_fullscreen = not is_fullscreen
                    pygame.display.toggle_fullscreen()
                    viewport.update_display_size(
                        screen.get_width(), screen.get_height()
                    )

            # Title screen intercepts all input before gameplay layers
            if title_screen.is_open:
                title_screen.process_event(event, screen_mouse_pos, surface=screen)
                continue

            # Spectator debug hotkeys & F3 HUD button hit-testing (screen space)
            if debug_manager.process_event(event):
                continue

            screen_mouse_pos = pygame.mouse.get_pos()
            virtual_mouse_pos = viewport.screen_to_virtual_pos(
                screen_mouse_pos, active_surface.get_size()
            )
            world_modal_open = (
                bookshelf_view.is_open
                or npc_menu_view.is_open
                or pause_menu_view.is_open
            )

            if event.type in (
                pygame.MOUSEBUTTONDOWN,
                pygame.MOUSEBUTTONUP,
                pygame.MOUSEMOTION,
            ):
                if not world_modal_open:
                    event.pos = virtual_mouse_pos

            # Input Routing Priority: Pause > Bookshelf > NPC Menu > CRT Terminal > WorldEngine
            if pause_menu_view.is_open:
                pause_menu_view.process_event(event, screen_mouse_pos, surface=screen)
            elif bookshelf_view.is_open:
                bookshelf_view.process_event(event, screen_mouse_pos, surface=screen)
            elif npc_menu_view.is_open:
                npc_menu_view.process_event(event, screen_mouse_pos, surface=screen)
            elif terminal_os.is_open or overlay_manager.is_active:
                overlay_manager.process_event(event, virtual_mouse_pos)
            elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                pause_menu_view.open()
            else:
                world_engine.process_event(event)

        # Update Phase
        if title_screen.is_open:
            title_screen.update(dt)
        elif terminal_os.is_open or overlay_manager.is_active:
            overlay_manager.update(dt)
        else:
            if npc_menu_view.is_open:
                npc_menu_view.update(dt)
            if not (
                bookshelf_view.is_open
                or npc_menu_view.is_open
                or pause_menu_view.is_open
            ):
                world_engine.update(dt)

        # Render Phase
        target_surface = pygame.display.get_surface()

        if title_screen.is_open:
            title_screen.render(target_surface, virtual_mouse_pos=screen_mouse_pos)
        elif terminal_os.is_open or overlay_manager.is_active:
            projection = viewport.get_projection(terminal_os.surface.get_size())
            frame = FrameContext.for_screen(
                target=target_surface,
                virtual_mouse_pos=virtual_mouse_pos,
                scale=projection.scale,
                offset=projection.offset,
                virtual_surface=terminal_os.surface,
            )
            target_surface.fill((0, 0, 0))
            overlay_manager.draw(frame)
        else:
            world_engine.render(world_engine.surface)
            debug_manager.render_world_debug(
                surface=world_engine.surface, world_engine=world_engine
            )
            viewport.render_to_screen(world_engine.surface, target_surface)

            if bookshelf_view.is_open:
                bookshelf_view.render(
                    target_surface, virtual_mouse_pos=screen_mouse_pos
                )
            elif npc_menu_view.is_open:
                npc_menu_view.render(
                    target_surface, virtual_mouse_pos=screen_mouse_pos
                )
            elif pause_menu_view.is_open:
                pause_menu_view.render(
                    target_surface, virtual_mouse_pos=screen_mouse_pos
                )

        if not title_screen.is_open:
            current_state = "COMPUTER" if terminal_os.is_open else "WORLD"
            debug_manager.render_ui_overlay(
                target_surface, current_state=current_state, fps=clock.get_fps()
            )

        pygame.display.flip()

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()