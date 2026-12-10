"""Map-agnostic 2D world coordinator.

Composes map loading, spatial collision, day/night window lighting, player/NPC
interaction, and Y-sorted tile/entity rendering without depending on game-specific
entity classes.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Tuple

import pygame

from engine.entity_factory import TriggerZone
from engine.event_bus import EventBus
from engine.world.collision import CollisionSystem
from engine.world.interaction import InteractionSystem
from engine.world.lighting import DayNightLightingSystem, LightSource
from engine.world.map_loader import MapData, MapLoader
from engine.world.renderer import WorldRenderer

NpcLoaderFn = Callable[[str, str], List[Any]]


class WorldEngine:
    """Coordinates map state, collision, lighting, interactions, and rendering."""

    def __init__(
        self,
        event_bus: Optional[EventBus] = None,
        map_path: str = "assets/maps/bedroom_player.tmx",
        player: Optional[Any] = None,
        npcs_dir: str = "data/npcs",
        npc_loader: Optional[NpcLoaderFn] = None,
        *args: Any,
        **kwargs: Any,
    ) -> None:
        self.event_bus = event_bus
        self.player = player
        self.npcs_dir = npcs_dir
        self.npc_loader = npc_loader

        self.map_path: str = map_path
        self.map_data: MapData
        self.tmx_data: Any
        self.tile_width: int = 32
        self.tile_height: int = 32
        self.width_tiles: int = 0
        self.height_tiles: int = 0
        self.pixel_width: int = 0
        self.pixel_height: int = 0
        self.surface: pygame.Surface

        self.walkable_polygons: List[Dict[str, Any]] = []
        self.solid_rects: List[pygame.Rect] = []
        self.triggers: List[TriggerZone] = []
        self.windows: List[pygame.Rect] = []
        self.lights: List[LightSource] = []
        self.npcs: List[Any] = []

        self.collision: CollisionSystem
        self.lighting: DayNightLightingSystem
        self.interaction: InteractionSystem
        self.renderer: WorldRenderer

        self.load_map(map_path)

    def load_map(self, map_path: str) -> None:
        """Loads or switches to a .tmx map and reinitializes all world subsystems."""
        self.map_path = map_path
        self.map_data = MapLoader.load(self.map_path)

        self.tmx_data = self.map_data.tmx_data
        self.tile_width = self.map_data.tile_width
        self.tile_height = self.map_data.tile_height
        self.width_tiles = self.map_data.width_tiles
        self.height_tiles = self.map_data.height_tiles
        self.pixel_width = self.map_data.pixel_width
        self.pixel_height = self.map_data.pixel_height
        self.surface = pygame.Surface((self.pixel_width, self.pixel_height))

        self.walkable_polygons = self.map_data.walkable_polygons
        self.solid_rects = self.map_data.solid_rects
        self.triggers = self.map_data.triggers
        self.windows = self.map_data.windows
        self.lights = self.map_data.lights

        self.collision = CollisionSystem(
            walkable_polygons=self.walkable_polygons,
            solid_rects=self.solid_rects,
        )
        self.lighting = DayNightLightingSystem(
            pixel_width=self.pixel_width,
            pixel_height=self.pixel_height,
            windows=self.windows,
            lights=self.lights,
            map_properties=dict(getattr(self.tmx_data, "properties", {})),
        )
        self.interaction = InteractionSystem(
            triggers=self.triggers,
            event_bus=self.event_bus,
        )
        self.renderer = WorldRenderer(
            tmx_data=self.tmx_data,
            tile_width=self.tile_width,
            tile_height=self.tile_height,
            lighting=self.lighting,
            interaction=self.interaction,
        )

        self.load_npcs()
        self.lighting.refresh()

    def load_map_objects(self) -> None:
        """Reloads map object layers from the active .tmx file and refreshes lighting."""
        MapLoader.populate_objects(self.map_path, self.map_data)
        self.lighting.invalidate_cache()
        self.lighting.refresh()

    def load_npcs(self) -> None:
        """Populates NPCs for the active map using the injected npc_loader callback."""
        if self.npc_loader is not None:
            self.npcs = self.npc_loader(self.map_path, self.npcs_dir)
        else:
            self.npcs = []

    def is_point_walkable(self, point: Tuple[float, float]) -> bool:
        """Returns True if the given world-space coordinate lies on walkable floor."""
        return self.collision.is_point_walkable(point)

    def process_event(self, event: pygame.event.Event) -> None:
        """Handles world-level keyboard input (such as 'E' to interact)."""
        if event.type == pygame.KEYDOWN and event.key == pygame.K_e:
            self.interact()

    def interact(self) -> None:
        """Attempts to interact with the nearest NPC or overlapping trigger zone."""
        self.interaction.interact(self.player, self.npcs)

    def dispatch_trigger(self, trigger: TriggerZone) -> None:
        """Activates a specific TriggerZone through the interaction subsystem."""
        self.interaction.dispatch_trigger(trigger)

    def update(self, dt: float) -> None:
        """Advances player movement, NPC AI/collision, and interaction proximity checks."""
        player_rect = (
            self.player.rect
            if self.player is not None and hasattr(self.player, "rect")
            else None
        )
        npc_rects = [npc.rect for npc in self.npcs]

        if self.player is not None and hasattr(self.player, "update"):
            self.player.update(
                dt,
                walkable_polygons=self.walkable_polygons,
                solid_rects=self.collision.get_player_solids(npc_rects),
                is_point_walkable_fn=self.collision.is_point_walkable,
            )

        for npc in self.npcs:
            npc.update(
                dt,
                is_point_walkable_fn=self.collision.is_point_walkable,
                solid_rects=self.collision.get_npc_solids(npc, self.npcs, player_rect),
            )

        self.interaction.update(dt, self.player, self.npcs)

    def render(
        self,
        surface: Optional[pygame.Surface] = None,
        camera_offset: Optional[pygame.Vector2] = None,
    ) -> pygame.Surface:
        """Renders the tilemap, Y-sorted actors, lighting, and interaction prompts."""
        target = surface if surface is not None else self.surface
        return self.renderer.render(
            target=target,
            player=self.player,
            npcs=self.npcs,
            camera_offset=camera_offset,
        )