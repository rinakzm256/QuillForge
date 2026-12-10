from __future__ import annotations
from typing import Any, List, Optional, Sequence, Tuple
import pygame
import pytmx

from modules.world.interaction import InteractionSystem
from modules.world.lighting import DayNightLightingSystem


class WorldRenderer:
    """Renders map layers, dynamic window skies, row-based Y-sorted actors, and lighting."""

    def __init__(
        self,
        tmx_data: pytmx.TiledMap,
        tile_width: int,
        tile_height: int,
        lighting: DayNightLightingSystem,
        interaction: InteractionSystem,
    ):
        self.tmx_data = tmx_data
        self.tile_width = tile_width
        self.tile_height = tile_height
        self.lighting = lighting
        self.interaction = interaction

    def _collect_ysort_actors(
        self,
        player: Optional[Any],
        npcs: Sequence[Any],
    ) -> List[Tuple[int, Any]]:
        """Builds a bottom-Y sorted list of all renderable world actors (Player + NPCs)."""
        actors: List[Tuple[int, Any]] = []

        if player and hasattr(player, "render"):
            p_bottom = (
                player.rect.bottom
                if hasattr(player, "rect")
                else int(getattr(getattr(player, "pos", None), "y", 0))
            )
            actors.append((p_bottom, player))

        for npc in npcs:
            actors.append((npc.sort_y, npc))

        actors.sort(key=lambda item: item[0])
        return actors

    @staticmethod
    def _resolve_special_layers(
        tile_layers: List[pytmx.TiledTileLayer],
    ) -> Tuple[Optional[pytmx.TiledTileLayer], Optional[pytmx.TiledTileLayer]]:
        """Auto-detects the Y-sort layer and window-sky backdrop layer for any map."""
        if not tile_layers:
            return None, None

        # 1. Y-sort layer: explicit property 'ysort=true' or last non-foreground tile layer
        ysort_layer: Optional[pytmx.TiledTileLayer] = None
        for layer in reversed(tile_layers):
            if getattr(layer, "properties", {}).get("ysort", False):
                ysort_layer = layer
                break
        if ysort_layer is None:
            for layer in reversed(tile_layers):
                if "foreground" not in getattr(layer, "name", "").lower():
                    ysort_layer = layer
                    break

        # 2. Sky backdrop layer: explicit 'sky_layer=true', 'Base'/'Background', or first tile layer
        sky_backdrop_layer: Optional[pytmx.TiledTileLayer] = None
        for layer in tile_layers:
            if getattr(layer, "properties", {}).get("sky_layer", False):
                sky_backdrop_layer = layer
                break
        if sky_backdrop_layer is None:
            for layer in tile_layers:
                if getattr(layer, "name", "").strip().lower() in ("base", "background"):
                    sky_backdrop_layer = layer
                    break
        if sky_backdrop_layer is None:
            sky_backdrop_layer = tile_layers[0]

        return ysort_layer, sky_backdrop_layer

    def render(
        self,
        target: pygame.Surface,
        player: Optional[Any],
        npcs: Sequence[Any],
        camera_offset: Optional[pygame.Vector2] = None,
    ) -> pygame.Surface:
        target.fill((0, 0, 0))
        self.lighting.refresh()

        ox = int(camera_offset.x) if camera_offset else 0
        oy = int(camera_offset.y) if camera_offset else 0

        actors = self._collect_ysort_actors(player, npcs)
        actor_idx = 0

        tile_layers = [
            layer
            for layer in self.tmx_data.visible_layers
            if isinstance(layer, pytmx.TiledTileLayer)
        ]
        ysort_layer, sky_backdrop_layer = self._resolve_special_layers(tile_layers)

        for layer in self.tmx_data.visible_layers:
            if isinstance(layer, pytmx.TiledTileLayer):
                if layer == ysort_layer:
                    for x, y, image in layer.tiles():
                        if image:
                            tile_bottom = (y + 1) * self.tile_height
                            while actor_idx < len(actors) and tile_bottom > actors[actor_idx][0]:
                                actors[actor_idx][1].render(target, camera_offset=camera_offset)
                                actor_idx += 1

                            px = x * self.tile_width - ox
                            py = y * self.tile_height - oy
                            target.blit(image, (px, py))
                else:
                    for x, y, image in layer.tiles():
                        if image:
                            px = x * self.tile_width - ox
                            py = y * self.tile_height - oy
                            target.blit(image, (px, py))

                # Render dynamic outside sky right after the backdrop layer
                if layer == sky_backdrop_layer:
                    self.lighting.render_window_skies(target, ox, oy)

            elif isinstance(layer, pytmx.TiledImageLayer):
                if layer.image:
                    target.blit(layer.image, (-ox, -oy))

        while actor_idx < len(actors):
            actors[actor_idx][1].render(target, camera_offset=camera_offset)
            actor_idx += 1

        self.lighting.apply_lighting(target, ox, oy)
        self.interaction.render_prompt(target, player, ox, oy)

        return target