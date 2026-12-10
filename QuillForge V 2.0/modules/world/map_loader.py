from __future__ import annotations
from dataclasses import dataclass, field
import os
from typing import Any, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET
import pygame
import pytmx
from pytmx.util_pygame import load_pygame

from modules.world.interaction import TriggerZone
from modules.world.lighting import LightSource, parse_color_property


@dataclass
class MapData:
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
    """Loads Tiled (.tmx) maps and extracts geometry, triggers, windows, and lights."""

    @staticmethod
    def load(map_path: str) -> MapData:
        if not os.path.exists(map_path):
            raise FileNotFoundError(f"Map file not found: {map_path}")

        tmx_data = load_pygame(map_path, pixel_alpha=True)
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
        MapLoader.populate_objects(map_path, data)
        return data

    @staticmethod
    def rect_from_object(obj: Any, points: Optional[Any]) -> pygame.Rect:
        """Computes a pygame.Rect from either polygon/polyline points or rectangle bounds."""
        if points:
            xs = [float(px) for px, _ in points]
            ys = [float(py) for _, py in points]
            min_x = int(round(min(xs)))
            min_y = int(round(min(ys)))
            max_x = int(round(max(xs)))
            max_y = int(round(max(ys)))
            return pygame.Rect(min_x, min_y, max(1, max_x - min_x), max(1, max_y - min_y))

        return pygame.Rect(
            int(round(float(getattr(obj, "x", 0) or 0))),
            int(round(float(getattr(obj, "y", 0) or 0))),
            int(round(float(getattr(obj, "width", 0) or 0))),
            int(round(float(getattr(obj, "height", 0) or 0))),
        )

    @classmethod
    def populate_objects(cls, map_path: str, data: MapData) -> None:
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

            # 1. Intercept 'window' objects (rectangle or polygon, on any layer)
            if type_key == "window" or obj_name == "window":
                data.windows.append(cls.rect_from_object(obj, points))
                continue

            # 2. Intercept 'light' objects on the visual layer (or any layer)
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

            # 3. Ignore remaining purely visual markers so they never create colliders/triggers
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

        # Fallback: Tiled 1.9+ stores 'Class' as XML attribute class="...", which older pytmx ignores
        if not data.windows or not data.lights:
            xml_windows, xml_lights = cls._extract_xml_visual_objects(map_path)
            if not data.windows and xml_windows:
                data.windows.extend(xml_windows)
                data.solid_rects = [r for r in data.solid_rects if r not in xml_windows]
                data.triggers = [t for t in data.triggers if t.rect not in xml_windows]
            if not data.lights and xml_lights:
                light_rects = [lt.rect for lt in xml_lights]
                data.lights.extend(xml_lights)
                data.solid_rects = [r for r in data.solid_rects if r not in light_rects]
                data.triggers = [t for t in data.triggers if t.rect not in light_rects]

    @staticmethod
    def _extract_xml_visual_objects(
        map_path: str,
    ) -> Tuple[List[pygame.Rect], List[LightSource]]:
        """Fallback XML parser for Tiled 1.9+ 'class' attributes on window & light objects."""
        xml_windows: List[pygame.Rect] = []
        xml_lights: List[LightSource] = []
        try:
            root = ET.parse(map_path).getroot()
            for obj_el in root.findall(".//objectgroup/object"):
                obj_cls = (
                    obj_el.attrib.get("class")
                    or obj_el.attrib.get("type")
                    or obj_el.attrib.get("name")
                    or ""
                ).strip().lower()
                if obj_cls not in ("window", "light"):
                    continue

                ox = float(obj_el.attrib.get("x", 0))
                oy = float(obj_el.attrib.get("y", 0))
                poly_el = obj_el.find("polygon") or obj_el.find("polyline")

                if poly_el is not None and poly_el.attrib.get("points"):
                    raw_pairs = [
                        tuple(map(float, pair.split(",")))
                        for pair in poly_el.attrib["points"].strip().split()
                    ]
                    xs = [ox + px for px, _ in raw_pairs]
                    ys = [oy + py for _, py in raw_pairs]
                    min_x, max_x = int(round(min(xs))), int(round(max(xs)))
                    min_y, max_y = int(round(min(ys))), int(round(max(ys)))
                    rect = pygame.Rect(
                        min_x, min_y, max(1, max_x - min_x), max(1, max_y - min_y)
                    )
                else:
                    w = int(round(float(obj_el.attrib.get("width", 0))))
                    h = int(round(float(obj_el.attrib.get("height", 0))))
                    rect = pygame.Rect(int(round(ox)), int(round(oy)), max(1, w), max(1, h))

                if obj_cls == "window":
                    xml_windows.append(rect)
                elif obj_cls == "light":
                    props: Dict[str, Any] = {}
                    for prop_el in obj_el.findall("./properties/property"):
                        pname = prop_el.attrib.get("name")
                        if pname:
                            props[pname] = prop_el.attrib.get("value", prop_el.text)
                    color = parse_color_property(props.get("color"))
                    level = float(props.get("level", 1.0))
                    radius = float(props["radius"]) if "radius" in props else None
                    intensity = float(props["intensity"]) if "intensity" in props else 1.0
                    xml_lights.append(
                        LightSource(
                            rect=rect,
                            color=color,
                            level=level,
                            radius=radius,
                            intensity=intensity,
                        )
                    )
        except Exception as e:
            print(f"[MapLoader Warning] XML visual object scan failed for '{map_path}': {e}")
        return xml_windows, xml_lights