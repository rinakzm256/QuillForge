"""Data-driven map object parser and runtime entity/trigger factory.

Single Responsibility:
    Translates raw Tiled (TMX) object nodes and JSON map schemas into runtime
    ``TriggerZone`` interactables, solid collision rectangles, and registered
    dynamic entities without hardcoding object types in engine modules.

Architecture & Coupling:
    - Stateless translator invoked by ``WorldEngine`` when loading room maps.
    - Injects ``EventBus`` into spawned ``TriggerZone`` instances so world objects
      can broadcast domain actions independently of ``WorldEngine``.
    - EventBus Subscriptions: None.
    - EventBus Emissions (dispatched when ``TriggerZone.trigger()`` is called):
        * ``INTERACTION_TRIGGERED`` (``action``, ``target_type``, ``properties``) —
          general interaction telemetry event.
        * ``<ACTION.UPPER()>`` (``**properties``) — dynamic domain action channel
          (e.g., ``OPEN_TERMINAL``, ``LOAD_AREA``, ``OPEN_BOOKSHELF``).

Dependencies:
    - Standard library: ``typing``
    - Third-party: ``pygame``
"""

from typing import Any, Callable, Dict, List, Optional

import pygame


# ==============================================================================
# TRIGGER ZONE (INTERACTIVE WORLD OBJECT)
# ==============================================================================


class TriggerZone:
    """Represents an interactive world zone parsed from TMX or JSON definitions.

    Encapsulates an axis-aligned bounding box in world space alongside the
    metadata required to broadcast an action event when the player interacts
    with or enters the zone.

    Attributes:
        rect (pygame.Rect): World-space bounding box defining the trigger area.
        type (str): Semantic object category (e.g., ``"computer"``, ``"door"``, ``"generic"``).
        action (str): Domain event channel name emitted upon activation.
        properties (Dict[str, Any]): Normalized custom map properties unpacked as
            keyword arguments when emitting the domain event.
        event_bus (Optional[Any]): Central pub/sub broker used to broadcast interactions.
    """

    def __init__(
        self,
        rect: pygame.Rect,
        obj_type: str,
        action: str,
        properties: Dict[str, Any],
        event_bus: Optional[Any] = None,
    ) -> None:
        """Initializes an interactive trigger zone.

        Args:
            rect: World-space bounding box for overlap/proximity checks.
            obj_type: Semantic category label for the interactive object.
            action: Event name to broadcast on activation (case-insensitive; emitted uppercase).
            properties: Key-value metadata passed as payload kwargs to subscribers.
            event_bus: Optional ``EventBus`` instance used to dispatch interaction events.
        """
        self.rect = rect
        self.type = obj_type
        self.action = action
        self.properties = properties
        self.event_bus = event_bus

    def trigger(self) -> None:
        """Dispatches interaction telemetry and the specific domain action via EventBus.

        Emits two signals in sequence:
        1. ``INTERACTION_TRIGGERED`` for global observers, audio/FX hooks, or logging.
        2. ``<ACTION.UPPER()>`` unpacked with ``**self.properties`` so target systems
           (e.g., ``TerminalOS``, ``WorldEngine``) receive direct parameters.
        """
        if not self.event_bus or not self.action:
            return

        # Broadcast general telemetry event for global observers
        self.event_bus.emit(
            "INTERACTION_TRIGGERED",
            action=self.action,
            target_type=self.type,
            properties=self.properties,
        )

        # Broadcast specific event action channel (e.g., "OPEN_TERMINAL", "LOAD_AREA")
        self.event_bus.emit(self.action.upper(), **self.properties)


# ==============================================================================
# ENTITY & MAP OBJECT FACTORY
# ==============================================================================


class EntityFactory:
    """Dynamic, data-driven factory for converting map node data into runtime entities

    and interaction trigger zones.

    Attributes:
        event_bus (Optional[Any]): Pub/sub broker injected into created ``TriggerZone`` objects.
        _registry (Dict[str, Callable[..., Any]]): Case-insensitive lookup table mapping
            entity type names to constructor callables.
    """

    # --------------------------------------------------------------------------
    # Initialization & Constructor Registry
    # --------------------------------------------------------------------------

    def __init__(self, event_bus: Optional[Any] = None) -> None:
        """Initializes the factory with an optional EventBus and empty type registry.

        Args:
            event_bus: Optional ``EventBus`` passed down to instantiated ``TriggerZone``s.
        """
        self.event_bus = event_bus
        self._registry: Dict[str, Callable[..., Any]] = {}

    def register(self, type_name: str, constructor: Callable[..., Any]) -> None:
        """Registers a custom entity constructor for O(1) case-insensitive lookup.

        Args:
            type_name: String identifier matching the map object's type key.
            constructor: Callable accepting ``**kwargs`` that returns a runtime entity.
        """
        self._registry[type_name.lower()] = constructor

    def create_entity(self, type_name: str, **kwargs: Any) -> Any | None:
        """Instantiates a registered entity by name with provided parameters.

        Args:
            type_name: Registered entity identifier (case-insensitive).
            **kwargs: Constructor keyword arguments forwarded to the registered callable.

        Returns:
            The instantiated entity object, or ``None`` if ``type_name`` is unregistered
            or raises an exception during construction.
        """
        key = type_name.lower()
        if key in self._registry:
            try:
                return self._registry[key](**kwargs)
            except Exception as e:
                print(
                    f"[EntityFactory Error] Failed to instantiate entity '{type_name}': {e}"
                )
                return None
        return None

    # --------------------------------------------------------------------------
    # Map Node Normalization & Layer Parsing
    # --------------------------------------------------------------------------

    def create_trigger_from_node(self, obj: Any) -> TriggerZone:
        """Normalizes TMX object nodes or JSON dictionaries into a standard TriggerZone.

        Handles structural differences between raw JSON dictionaries and ``pytmx``
        object instances, defaulting missing dimensions to ``32x32`` and mirroring
        normalized ``type`` and ``action`` keys into ``properties`` so subscribers
        receive full context.

        Args:
            obj: Either a raw ``dict`` (from JSON map data) or a ``pytmx`` map object.

        Returns:
            A configured ``TriggerZone`` bound to ``self.event_bus``.
        """
        # Normalize properties dictionary across both dict and object-attribute sources
        props = dict(getattr(obj, "properties", {}) or {})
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
            obj_type = getattr(obj, "type", None) or props.get(
                "type", "generic"
            )
            # In Tiled (TMX), designers often put the action verb in the object's Name field
            action = props.get("action", getattr(obj, "name", ""))

        rect = pygame.Rect(x, y, w, h)
        # Ensure normalized type/action are present when **properties is unpacked on trigger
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
    ) -> tuple[List[pygame.Rect], List[TriggerZone]]:
        """Partitions a map object layer into solid collision boxes and trigger zones.

        Classification rules:
        - Polygon objects (``obj.points``) are skipped because ``WorldEngine`` parses
          them separately as walkable floor boundaries.
        - Objects with ``solid=True`` or belonging to a layer containing ``"collision"``
          in its name become solid ``pygame.Rect`` obstacles.
        - All remaining rectangular objects are converted into ``TriggerZone`` instances.

        Args:
            objects_layer: Iterable of Tiled map objects from an object layer.

        Returns:
            A 2-tuple ``(solid_rects, triggers)`` containing world-space collision
            rectangles and interactive ``TriggerZone`` objects.
        """
        solid_rects = []
        triggers = []

        for obj in objects_layer:
            # Skip polygon geometries (handled separately by WorldEngine walkable bounds)
            if hasattr(obj, "points") and obj.points:
                continue

            props = getattr(obj, "properties", {}) or {}
            is_solid = props.get("solid", False) or (
                getattr(obj, "layer", None)
                and "collision" in obj.layer.name.lower()
            )

            # Default dimensions to 0 here (unlike 32 in create_trigger_from_node)
            # so zero-size point markers do not accidentally become 32x32 solid walls.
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