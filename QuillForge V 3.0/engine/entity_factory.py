"""Data-driven map object parser and runtime entity/trigger factory.

Translates Tiled (TMX) object nodes and JSON map schemas into runtime
TriggerZone interactables, solid collision rectangles, and registered dynamic
entities without hardcoding object types inside engine modules.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

import pygame

from engine.event_bus import EventBus


# ==============================================================================
# TYPED WORLD INTERACTION EVENTS
# ==============================================================================


@dataclass(frozen=True)
class InteractionTriggered:
    """General telemetry event emitted whenever any world trigger is activated."""

    action: str
    target_type: str
    properties: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class WorldActionTriggered:
    """Domain action event emitted when a trigger activates (e.g., OPEN_TERMINAL)."""

    action: str
    target_type: str
    properties: Dict[str, Any] = field(default_factory=dict)


# ==============================================================================
# TRIGGER ZONE
# ==============================================================================


class TriggerZone:
    """Interactive world-space bounding box parsed from TMX or JSON map data."""

    def __init__(
        self,
        rect: pygame.Rect,
        obj_type: str,
        action: str,
        properties: Dict[str, Any],
        event_bus: Optional[EventBus] = None,
    ) -> None:
        self.rect = rect
        self.type = obj_type
        self.action = action
        self.properties = properties
        self.event_bus = event_bus

    def trigger(self) -> None:
        """Broadcasts general interaction telemetry and the specific world action."""
        if self.event_bus is None or not self.action:
            return

        normalized_action = self.action.upper()
        payload = dict(self.properties)

        self.event_bus.emit(
            InteractionTriggered(
                action=normalized_action,
                target_type=self.type,
                properties=payload,
            )
        )
        self.event_bus.emit(
            WorldActionTriggered(
                action=normalized_action,
                target_type=self.type,
                properties=payload,
            )
        )


# ==============================================================================
# ENTITY & MAP OBJECT FACTORY
# ==============================================================================


class EntityFactory:
    """Factory that converts map node definitions into runtime entities and triggers."""

    def __init__(self, event_bus: Optional[EventBus] = None) -> None:
        self.event_bus = event_bus
        self._registry: Dict[str, Callable[..., Any]] = {}

    def register(self, type_name: str, constructor: Callable[..., Any]) -> None:
        """Registers an entity constructor callable for case-insensitive lookup."""
        self._registry[type_name.lower()] = constructor

    def create_entity(self, type_name: str, **kwargs: Any) -> Optional[Any]:
        """Instantiates a registered entity by name, or returns None if unregistered."""
        constructor = self._registry.get(type_name.lower())
        if constructor is None:
            return None

        try:
            return constructor(**kwargs)
        except Exception as exc:
            print(f"[EntityFactory] Failed to instantiate '{type_name}': {exc}")
            return None

    def create_trigger_from_node(self, obj: Any) -> TriggerZone:
        """Normalizes a TMX object node or JSON dictionary into a TriggerZone."""
        props: Dict[str, Any] = dict(getattr(obj, "properties", {}) or {})

        if isinstance(obj, dict):
            props.update(obj.get("properties", {}))
            x = int(obj.get("x", 0))
            y = int(obj.get("y", 0))
            w = int(obj.get("width", 32))
            h = int(obj.get("height", 32))
            obj_type = obj.get("type", props.get("type", "generic"))
            action = obj.get("action", props.get("action", ""))
        else:
            x = int(getattr(obj, "x", 0))
            y = int(getattr(obj, "y", 0))
            w = int(getattr(obj, "width", 32))
            h = int(getattr(obj, "height", 32))
            obj_type = getattr(obj, "type", None) or props.get("type", "generic")
            # Tiled designers frequently place the action verb in the object's Name field.
            action = props.get("action", getattr(obj, "name", ""))

        rect = pygame.Rect(x, y, w, h)
        props["type"] = obj_type
        props["action"] = action

        return TriggerZone(
            rect=rect,
            obj_type=obj_type,
            action=action,
            properties=props,
            event_bus=self.event_bus,
        )

    def parse_map_objects(
        self, objects_layer: List[Any]
    ) -> Tuple[List[pygame.Rect], List[TriggerZone]]:
        """Partitions a map object layer into solid collision boxes and trigger zones.

        Polygon objects are skipped because walkable boundaries are parsed separately.
        Objects marked ``solid=True`` or residing on a layer with ``"collision"`` in
        its name become solid obstacles; all other rectangular objects become triggers.
        """
        solid_rects: List[pygame.Rect] = []
        triggers: List[TriggerZone] = []

        for obj in objects_layer:
            if hasattr(obj, "points") and obj.points:
                continue

            props = getattr(obj, "properties", {}) or {}
            layer = getattr(obj, "layer", None)
            is_solid = bool(props.get("solid", False)) or (
                layer is not None and "collision" in layer.name.lower()
            )

            # Default missing dimensions to 0 so point markers do not create 32x32 walls.
            rect = pygame.Rect(
                int(getattr(obj, "x", 0)),
                int(getattr(obj, "y", 0)),
                int(getattr(obj, "width", 0) or 0),
                int(getattr(obj, "height", 0) or 0),
            )

            if is_solid:
                solid_rects.append(rect)
            else:
                triggers.append(self.create_trigger_from_node(obj))

        return solid_rects, triggers