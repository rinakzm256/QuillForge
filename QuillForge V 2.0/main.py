from __future__ import annotations
import sys
import pygame
from typing import Any

from core.viewport import ViewportManager
from core.event_bus import EventBus
from core.save_manager import SaveManager
from core.debug_manager import DebugManager
from entities.player import Player
from modules.world.world_engine import WorldEngine
from modules.terminal.terminal_os import TerminalOS
from modules.ui.bookshelf import BookshelfView
from modules.ui.npc_menu import NPCMenuView


def main() -> None:
    pygame.init()

    # 1. Base Window & Resolution Setup
    WINDOW_WIDTH, WINDOW_HEIGHT = 1280, 720
    flags = pygame.RESIZABLE
    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT), flags)
    pygame.display.set_caption("QuillForge")
    clock = pygame.time.Clock()

    viewport = ViewportManager(display_width=WINDOW_WIDTH, display_height=WINDOW_HEIGHT)

    # 2. Core Infrastructure Subsystems
    event_bus = EventBus()
    save_manager = SaveManager(slot_name="save_slot_1", event_bus=event_bus)
    debug_manager = DebugManager(event_bus=event_bus, save_manager=save_manager)

    # 3. Game Engine Modules (Top-Level Only)
    player = Player(x=120, y=140, speed=110)
    world_engine = WorldEngine(
        event_bus=event_bus,
        save_manager=save_manager,
        map_path="assets/maps/bedroom_player.tmx",
        player=player,
    )

    terminal_os = TerminalOS(
        event_bus=event_bus,
        save_manager=save_manager,
        width=320,
        height=180,
    )

    bookshelf_view = BookshelfView(
        event_bus=event_bus,
        save_manager=save_manager,
    )

    npc_menu_view = NPCMenuView(
        event_bus=event_bus,
        save_manager=save_manager,
    )

    # 4. State Management
    current_state = ["WORLD"]

    def open_terminal(**kwargs: Any) -> None:
        current_state[0] = "COMPUTER"
        pygame.key.start_text_input()

    def close_terminal(**kwargs: Any) -> None:
        current_state[0] = "WORLD"
        pygame.key.stop_text_input()

    event_bus.subscribe("OPEN_TERMINAL", open_terminal)
    event_bus.subscribe("CLOSE_TERMINAL", close_terminal)

    # 5. Main Game Loop
    running = True
    is_fullscreen = False

    while running:
        dt = clock.tick(60) / 1000.0
        active_surface = (
            terminal_os.surface if current_state[0] == "COMPUTER" else world_engine.surface
        )
        screen_mouse_pos = pygame.mouse.get_pos()
        virtual_mouse_pos = viewport.screen_to_virtual_pos(
            screen_mouse_pos, active_surface
        )

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                running = False

            elif event.type == pygame.VIDEORESIZE:
                # Block standard resize logic if the OS just forced a fullscreen resize
                if not is_fullscreen:
                    WINDOW_WIDTH, WINDOW_HEIGHT = event.w, event.h
                    screen = pygame.display.set_mode((WINDOW_WIDTH, WINDOW_HEIGHT), pygame.RESIZABLE)
                    viewport.update_display_size(WINDOW_WIDTH, WINDOW_HEIGHT)

            elif event.type == pygame.KEYDOWN:
                if event.key == pygame.K_F11 or (
                    event.key == pygame.K_RETURN and (event.mod & pygame.KMOD_ALT)
                ):
                    is_fullscreen = not is_fullscreen
                    pygame.display.toggle_fullscreen()
                    viewport.update_display_size(screen.get_width(), screen.get_height())

            if debug_manager.process_event(event):
                continue

            screen_mouse_pos = pygame.mouse.get_pos()
            virtual_mouse_pos = viewport.screen_to_virtual_pos(
                screen_mouse_pos, active_surface
            )
            world_modal_open = bookshelf_view.is_open or npc_menu_view.is_open

            if event.type in (
                pygame.MOUSEBUTTONDOWN,
                pygame.MOUSEBUTTONUP,
                pygame.MOUSEMOTION,
            ):
                if not world_modal_open:
                    event.pos = virtual_mouse_pos

            # Input Routing Priority: Bookshelf > NPC Menu > CRT Computer > World Engine
            if bookshelf_view.is_open:
                bookshelf_view.process_event(event, screen_mouse_pos, surface=screen)
            elif npc_menu_view.is_open:
                npc_menu_view.process_event(event, screen_mouse_pos, surface=screen)
            elif current_state[0] == "COMPUTER":
                handled = terminal_os.process_event(event, virtual_mouse_pos)
                if not handled and event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    close_terminal()
            else:
                world_engine.process_event(event)

        # Update Phase
        if current_state[0] == "WORLD":
            if npc_menu_view.is_open:
                npc_menu_view.update(dt)
            if not (bookshelf_view.is_open or npc_menu_view.is_open):
                world_engine.update(dt)
        elif current_state[0] == "COMPUTER":
            terminal_os.update(dt)

        # Render Phase
        target_surface = pygame.display.get_surface()

        if current_state[0] == "COMPUTER":
            terminal_os.render(
                terminal_os.surface, virtual_mouse_pos=virtual_mouse_pos
            )
            viewport.render_to_screen(terminal_os.surface, target_surface)
            terminal_os.render_high_res_overlay(
                target_surface, virtual_mouse_pos=virtual_mouse_pos
            )
        else:
            world_engine.render(world_engine.surface)
            debug_manager.render_world_debug(
                surface=world_engine.surface, world_engine=world_engine
            )
            # 1. Render low-res pixel art world onto screen display using sharp nearest-neighbor scale
            viewport.render_to_screen(world_engine.surface, target_surface)

            # 2. Render high-res UI overlays on top of screen if open
            if bookshelf_view.is_open:
                bookshelf_view.render(
                    target_surface, virtual_mouse_pos=screen_mouse_pos
                )
            elif npc_menu_view.is_open:
                npc_menu_view.render(
                    target_surface, virtual_mouse_pos=screen_mouse_pos
                )

        debug_manager.render_ui_overlay(
            target_surface, current_state=current_state[0], fps=clock.get_fps()
        )

        pygame.display.flip()

    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()