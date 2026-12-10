"""XML fallback scanner for Tiled 1.9+ 'class' attributes on visual map objects.

Older versions of pytmx ignore Tiled's ``class="..."`` XML attribute on object
nodes. This helper scans the raw ``.tmx`` XML directly to recover ``window``
and ``light`` definitions when pytmx does not expose them.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple
import xml.etree.ElementTree as ET

import pygame

from engine.world.lighting import LightSource
from engine.world.lighting_math import parse_color_property


def extract_xml_visual_objects(
    map_path: str,
) -> Tuple[List[pygame.Rect], List[LightSource]]:
    """Scans a .tmx XML file for 'window' and 'light' objects defined via 'class'."""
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
                    prop_name = prop_el.attrib.get("name")
                    if prop_name:
                        props[prop_name] = prop_el.attrib.get("value", prop_el.text)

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
    except Exception as exc:
        print(f"[MapLoader] XML visual object scan failed for '{map_path}': {exc}")

    return xml_windows, xml_lights