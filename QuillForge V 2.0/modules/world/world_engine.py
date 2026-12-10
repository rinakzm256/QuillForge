from __future__ import annotations
from typing import Any, Dict, List, Optional, Tuple
import pygame

try:
    from entities.npc import NPC
except ImportError:
    from npc import NPC  # type: ignore

from modules.world.collision import CollisionSystem
from modules.world.interaction import InteractionSystem, TriggerZone
from modules.world.lighting import DayNightLightingSystem, LightSource
from modules.world.map_loader import MapData, MapLoader
from modules.world.renderer import WorldRenderer


class WorldEngine:
    """Map-agnostic world coordinator composing map loading, collision, lighting, interaction, and rendering."""

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        map_path: str = "assets/maps/bedroom_player.tmx",
        player: Optional[Any] = None,
        npcs_dir: str = "data/npcs",
        *args: Any,
        **kwargs: Any,
    ):
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.player = player
        self.npcs_dir = npcs_dir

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
        self.npcs: List[NPC] = []

        self.collision: CollisionSystem
        self.lighting: DayNightLightingSystem
        self.interaction: InteractionSystem
        self.renderer: WorldRenderer

        self.load_map(map_path)

    def load_map(self, map_path: str) -> None:
        """Loads or switches to any .tmx map and reinitializes all world subsystems."""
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
        """Reloads map objects from the active .tmx file and refreshes subsystems."""
        MapLoader.populate_objects(self.map_path, self.map_data)
        self.lighting.invalidate_cache()
        self.lighting.refresh()

    def load_npcs(self) -> None:
        """Loads all NPCs whose JSON placement rules match the active map."""
        self.npcs = NPC.load_for_map(self.map_path, npcs_dir=self.npcs_dir)

    def is_point_walkable(self, point: Tuple[float, float]) -> bool:
        return self.collision.is_point_walkable(point)

    def process_event(self, event: pygame.event.Event) -> None:
        if event.type == pygame.KEYDOWN and event.key == pygame.K_e:
            self.interact()

    def interact(self) -> None:
        self.interaction.interact(self.player, self.npcs)

    def dispatch_trigger(self, trigger: TriggerZone) -> None:
        self.interaction.dispatch_trigger(trigger)

    def update(self, dt: float) -> None:
        player_rect = (
            self.player.rect
            if self.player and hasattr(self.player, "rect")
            else None
        )
        npc_rects = [npc.rect for npc in self.npcs]

        if self.player and hasattr(self.player, "update"):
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
        target = surface if surface is not None else self.surface
        return self.renderer.render(
            target=target,
            player=self.player,
            npcs=self.npcs,
            camera_offset=camera_offset,
        )