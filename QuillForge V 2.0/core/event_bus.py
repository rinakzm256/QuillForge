"""Central Publish/Subscribe event broker for decoupling game systems.

Single Responsibility:
    Routes high-level domain events (e.g., ``OPEN_TERMINAL``, ``LOAD_AREA``,
    ``CONTRACT_ACCEPTED``) between publishers and subscribers without requiring
    either side to import or reference the other.

Architecture & Coupling:
    - Core communication backbone shared across engine, persistence, and UI layers.
    - Separates domain events from raw Pygame hardware input events (which flow
      top-down from ``main.py`` via ``.process_event(event)``).
    - Calling Conventions enforced by ``emit()``:
        * **Channel subscribers** (``subscribe`` / ``once``) are invoked with
          unpacked keyword arguments: ``callback(**kwargs)``.
        * **Global observers** (``subscribe_all``) are invoked with two positional
          arguments: ``observer(event_type, kwargs)``.
    - EventBus Subscriptions: None (manages subscriber registries for other modules).
    - EventBus Emissions: Dispatches whatever ``event_type`` callers pass to ``emit()``.

Dependencies:
    - Standard library: ``collections``, ``typing``
"""

from collections import defaultdict
from typing import Any, Callable, Dict, List, Optional


class EventBus:
    """Central Publish/Subscribe event broker for decoupling game systems.

    Supports persistent channel subscriptions, single-fire (``once``) listeners,
    and global wildcard observers for telemetry/debugging—all with per-callback
    exception isolation so one failing listener cannot crash the frame loop.

    Attributes:
        _listeners (Dict[str, List[Callable[..., None]]]): Maps event channel names
            to lists of persistent subscriber callbacks.
        _once_listeners (Dict[str, List[Callable[..., None]]]): Maps event channel
            names to lists of single-shot callbacks removed upon first dispatch.
        _global_observers (List[Callable[[str, Dict[str, Any]], None]]): Wildcard
            callbacks notified on every emitted event regardless of channel.
    """

    # ==========================================================================
    # INITIALIZATION
    # ==========================================================================

    def __init__(self) -> None:
        """Initializes empty subscriber registries for persistent, one-time, and global listeners."""
        self._listeners: Dict[str, List[Callable[..., None]]] = defaultdict(list)
        self._once_listeners: Dict[str, List[Callable[..., None]]] = defaultdict(list)
        self._global_observers: List[Callable[[str, Dict[str, Any]], None]] = []

    # ==========================================================================
    # SUBSCRIPTION MANAGEMENT
    # ==========================================================================

    def subscribe(self, event_type: str, callback: Callable[..., None]) -> None:
        """Registers a persistent listener for a specific event channel.

        Duplicate registrations of the exact same callable on the same channel
        are ignored to prevent double-firing.

        Args:
            event_type: Uppercase domain event channel name (e.g., ``"OPEN_TERMINAL"``).
            callback: Callable accepting ``**kwargs`` matching the emitted payload.
        """
        if callback not in self._listeners[event_type]:
            self._listeners[event_type].append(callback)

    def once(self, event_type: str, callback: Callable[..., None]) -> None:
        """Registers a listener that automatically unsubscribes after executing once.

        Useful for one-off state transitions, tutorials, or deferred cleanup hooks.

        Args:
            event_type: Domain event channel name to listen on.
            callback: Callable accepting ``**kwargs`` invoked on the next emission.
        """
        if callback not in self._once_listeners[event_type]:
            self._once_listeners[event_type].append(callback)

    def unsubscribe(self, event_type: str, callback: Callable[..., None]) -> None:
        """Removes a listener from both persistent and one-time registries for a channel.

        Prunes empty channel keys from the internal dictionaries to keep memory clean
        and ensure ``has_listeners()`` checks remain fast.

        Args:
            event_type: Domain event channel name.
            callback: Previously registered callable to detach.
        """
        if event_type in self._listeners and callback in self._listeners[event_type]:
            self._listeners[event_type].remove(callback)
            if not self._listeners[event_type]:
                del self._listeners[event_type]

        if event_type in self._once_listeners and callback in self._once_listeners[event_type]:
            self._once_listeners[event_type].remove(callback)
            if not self._once_listeners[event_type]:
                del self._once_listeners[event_type]

    def subscribe_all(self, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        """Subscribes a global observer to receive every emitted event across all channels.

        Primarily used by ``DebugManager`` for live telemetry feeds. Note that
        global observers receive ``(event_type, kwargs_dict)`` positionally rather
        than unpacked ``**kwargs``.

        Args:
            callback: Observer callable with signature ``(event_type: str, payload: dict)``.
        """
        if callback not in self._global_observers:
            self._global_observers.append(callback)

    def unsubscribe_all(self, callback: Callable[[str, Dict[str, Any]], None]) -> None:
        """Detaches a previously registered global observer callable.

        Args:
            callback: Global observer function to remove.
        """
        if callback in self._global_observers:
            self._global_observers.remove(callback)

    # ==========================================================================
    # EVENT DISPATCH & REGISTRY UTILITIES
    # ==========================================================================

    def emit(self, event_type: str, **kwargs: Any) -> None:
        """Dispatches an event payload to global observers, persistent listeners, and once-listeners.

        Execution order and safety guarantees:
            1. Global observers receive ``(event_type, kwargs)`` first so telemetry
               records the trigger event before downstream handlers emit follow-up events.
            2. Persistent subscribers receive ``(**kwargs)`` over a shallow list copy
               so listeners can safely unsubscribe mid-dispatch without mutating the
               active iterator.
            3. One-time subscribers have their channel queue popped *before* execution
               so re-entrant emissions of the same event cannot fire them twice.

        Args:
            event_type: Domain event channel name (e.g., ``"BALANCE_UPDATED"``).
            **kwargs: Arbitrary key-value payload unpacked into subscriber callbacks.
        """
        # 1. Notify global observers (e.g., DebugManager telemetry logging)
        for observer in list(self._global_observers):
            try:
                observer(event_type, kwargs)
            except Exception as e:
                print(f"[EventBus Error] Global observer failed on '{event_type}': {e}")

        # 2. Standard subscribers (shallow list copy prevents RuntimeError on mid-event unsubscribe)
        if event_type in self._listeners:
            for callback in list(self._listeners[event_type]):
                try:
                    callback(**kwargs)
                except Exception as e:
                    print(f"[EventBus Error] Callback failed on '{event_type}': {e}")

        # 3. One-time subscribers (delete queue before invoking to prevent re-entrant double-fire)
        if event_type in self._once_listeners:
            callbacks = list(self._once_listeners[event_type])
            del self._once_listeners[event_type]
            for callback in callbacks:
                try:
                    callback(**kwargs)
                except Exception as e:
                    print(f"[EventBus Error] One-time callback failed on '{event_type}': {e}")

    def clear(self, event_type: Optional[str] = None) -> None:
        """Clears listeners for a specific event channel or resets the entire broker.

        Args:
            event_type: Specific channel name to purge. If ``None``, wipes all
                persistent listeners, one-time listeners, and global observers.
        """
        if event_type:
            self._listeners.pop(event_type, None)
            self._once_listeners.pop(event_type, None)
        else:
            self._listeners.clear()
            self._once_listeners.clear()
            self._global_observers.clear()

    def has_listeners(self, event_type: str) -> bool:
        """Checks whether any persistent or one-time callbacks are bound to a channel.

        Args:
            event_type: Domain event channel name to inspect.

        Returns:
            ``True`` if at least one channel subscriber is registered, ``False`` otherwise.
        """
        return bool(self._listeners.get(event_type) or self._once_listeners.get(event_type))