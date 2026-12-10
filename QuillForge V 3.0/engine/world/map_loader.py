"""Tiled (.tmx) map loader and object-layer geometry/trigger extractor."""

from __future__ import annotations

from dataclasses import dataclass, field
import os
import sys
from typing import Any, Dict, List, Optional

import pygame
import pytmx
from pytmx.util_pygame import load_pygame

from engine.entity_factory import TriggerZone
from engine.world.lighting import LightSource
from engine.world.lighting_math import parse_color_property
from engine.world.tmx_xml_fallback import extract_xml_visual_objects


def _resolve_resource_path(relative_path: str) -> str:
    """Resolves bundled asset paths for both source runs and PyInstaller builds."""
    if os.path.isabs(relative_path):
        return relative_path
    base_dir = getattr(sys, "_MEIPASS", os.path.abspath("."))
    return os.path.join(base_dir, relative_path)


@dataclass
class MapData:
    """Container holding loaded TMX tile data and extracted spatial objects."""

    tmx_data: pytmx.TiledMap
    tile_width: int
    tile_height: int
    width_tiles: int
    height_tiles: int
    pixel_width: int
    pixel_height: int
    walkable_polygons: List[Dict[str, Any]] = field(default_factory=list)
    solid_rects: List[pygame.Rect] = field(default_factory=list)
    triggers: List[TriggerZone] = field(default_factory=list)
    windows: List[pygame.Rect] = field(default_factory=list)
    lights: List[LightSource] = field(default_factory=list)


class MapLoader:
    """Parses Tiled (.tmx) files into walkable bounds, colliders, triggers, and lights."""

    @staticmethod
    def load(map_path: str) -> MapData:
        """Loads a .tmx map from disk and populates its spatial object lists."""
        resolved_path = _resolve_resource_path(map_path)
        if not os.path.exists(resolved_path):
            raise FileNotFoundError(f"Map file not found: {resolved_path}")

        tmx_data = load_pygame(resolved_path, pixel_alpha=True)
        tile_width = tmx_data.tilewidth
        tile_height = tmx_data.tileheight
        width_tiles = tmx_data.width
        height_tiles = tmx_data.height

        data = MapData(
            tmx_data=tmx_data,
            tile_width=tile_width,
            tile_height=tile_height,
            width_tiles=width_tiles,
            height_tiles=height_tiles,
            pixel_width=width_tiles * tile_width,
            pixel_height=height_tiles * tile_height,
        )
        MapLoader.populate_objects(resolved_path, data)
        return data

    @staticmethod
    def rect_from_object(obj: Any, points: Optional[Any]) -> pygame.Rect:
        """Builds an axis-aligned bounding box from polygon points or rectangle bounds."""
        if points:
            xs = [float(px) for px, _ in points]
            ys = [float(py) for _, py in points]
            min_x, max_x = int(round(min(xs))), int(round(max(xs)))
            min_y, max_y = int(round(min(ys))), int(round(max(ys)))
            return pygame.Rect(
                min_x, min_y, max(1, max_x - min_x), max(1, max_y - min_y)
            )

        return pygame.Rect(
            int(round(float(getattr(obj, "x", 0) or 0))),
            int(round(float(getattr(obj, "y", 0) or 0))),
            int(round(float(getattr(obj, "width", 0) or 0))),
            int(round(float(getattr(obj, "height", 0) or 0))),
        )

    @classmethod
    def populate_objects(cls, map_path: str, data: MapData) -> None:
        """Extracts windows, lights, walkable polygons, solid walls, and triggers."""
        data.walkable_polygons.clear()
        data.solid_rects.clear()
        data.triggers.clear()
        data.windows.clear()
        data.lights.clear()

        for obj in data.tmx_data.objects:
            points = getattr(obj, "points", None)
            obj_type = (
                getattr(obj, "type", None)
                or getattr(obj, "class_", None)
                or obj.properties.get("class")
                or obj.properties.get("type")
                or "generic"
            )
            type_key = str(obj_type).strip().lower()
            obj_name = str(getattr(obj, "name", "") or "").strip().lower()

            layer = getattr(obj, "layer", None)
            layer_name = getattr(layer, "name", "").lower() if layer else ""

            # 1. Intercept 'window' cutouts (rectangle or polygon, on any layer).
            if type_key == "window" or obj_name == "window":
                data.windows.append(cls.rect_from_object(obj, points))
                continue

            # 2. Intercept 'light' emitters on any layer.
            if type_key == "light" or obj_name == "light":
                rect = cls.rect_from_object(obj, points)
                color = parse_color_property(obj.properties.get("color"))
                level = float(obj.properties.get("level", 1.0))
                raw_radius = obj.properties.get("radius")
                radius = float(raw_radius) if raw_radius is not None else None
                intensity = float(obj.properties.get("intensity", 1.0))
                data.lights.append(
                    LightSource(
                        rect=rect,
                        color=color,
                        level=level,
                        radius=radius,
                        intensity=intensity,
                    )
                )
                continue

            # 3. Skip remaining decorative markers on visual-only layers.
            if "visual" in layer_name:
                continue

            if points:
                world_points = [(float(px), float(py)) for px, py in points]
                data.walkable_polygons.append(
                    {
                        "id": getattr(obj, "id", 0),
                        "name": getattr(obj, "name", ""),
                        "points": world_points,
                        "walkable": obj.properties.get("walkable", True),
                        "properties": dict(obj.properties),
                    }
                )
            else:
                rect = cls.rect_from_object(obj, None)
                action = obj.properties.get("action", getattr(obj, "name", ""))

                props = dict(obj.properties)
                props["type"] = obj_type
                props["action"] = action
                props["id"] = getattr(obj, "id", 0)

                if obj.properties.get("solid", False) or "collision" in layer_name:
                    data.solid_rects.append(rect)
                else:
                    data.triggers.append(
                        TriggerZone(
                            rect=rect,
                            obj_type=obj_type,
                            action=action,
                            properties=props,
                        )
                    )

        # Recover Tiled 1.9+ 'class' objects if pytmx did not expose them.
        if not data.windows or not data.lights:
            xml_windows, xml_lights = extract_xml_visual_objects(map_path)
            if not data.windows and xml_windows:
                data.windows.extend(xml_windows)
                data.solid_rects = [r for r in data.solid_rects if r not in xml_windows]
                data.triggers = [t for t in data.triggers if t.rect not in xml_windows]
            if not data.lights and xml_lights:
                light_rects = [lt.rect for lt in xml_lights]
                data.lights.extend(xml_lights)
                data.solid_rects = [r for r in data.solid_rects if r not in light_rects]
                data.triggers = [t for t in data.triggers if t.rect not in light_rects]