"""Publish/Subscribe event broker for decoupled cross-system communication.

Provides typed channel subscriptions, legacy string-channel support, single-fire
listeners, and wildcard observers so independent subsystems (such as WorldEngine,
SaveManager, and UI overlays) can react to state changes without importing one
another.
"""

from __future__ import annotations

from collections import defaultdict
import inspect
from typing import Any, Callable, Dict, List, Optional, Type, TypeVar

T = TypeVar("T")


def _dispatch_callback(
    callback: Callable[..., Any],
    event: Any,
    kwargs: Dict[str, Any],
) -> None:
    """Invokes a subscriber matching either typed-event or legacy-kwargs signatures."""
    if not isinstance(event, str):
        if kwargs:
            callback(event, **kwargs)
        else:
            callback(event)
        return

    if kwargs:
        try:
            sig = inspect.signature(callback)
            params = sig.parameters.values()
            accepts_var_kw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD for p in params
            )
            accepts_named_kw = any(p.name in kwargs for p in params)
            if accepts_var_kw or accepts_named_kw:
                callback(**kwargs)
            else:
                callback(dict(kwargs))
        except (TypeError, ValueError):
            callback(**kwargs)
        return

    try:
        sig = inspect.signature(callback)
        required_positional = [
            p
            for p in sig.parameters.values()
            if p.kind
            in (
                inspect.Parameter.POSITIONAL_ONLY,
                inspect.Parameter.POSITIONAL_OR_KEYWORD,
            )
            and p.default is inspect.Parameter.empty
        ]
        if required_positional:
            callback(None)
        else:
            callback()
    except (TypeError, ValueError):
        callback()


class EventBus:
    """In-process event broker dispatching typed event objects and named channels."""

    def __init__(self) -> None:
        self._listeners: Dict[Any, List[Callable[..., None]]] = defaultdict(list)
        self._once_listeners: Dict[Any, List[Callable[..., None]]] = defaultdict(list)
        self._global_observers: List[Callable[[Any], None]] = []

    def subscribe(self, event_type: Any, callback: Callable[..., None]) -> None:
        """Registers a persistent listener for a given event class or channel name.

        Duplicate registrations of the same callable on the same event channel
        are ignored.
        """
        if callback not in self._listeners[event_type]:
            self._listeners[event_type].append(callback)

    def once(self, event_type: Any, callback: Callable[..., None]) -> None:
        """Registers a listener that automatically detaches after its first invocation."""
        if callback not in self._once_listeners[event_type]:
            self._once_listeners[event_type].append(callback)

    def unsubscribe(self, event_type: Any, callback: Callable[..., None]) -> None:
        """Detaches a listener from both persistent and one-time registries."""
        if event_type in self._listeners and callback in self._listeners[event_type]:
            self._listeners[event_type].remove(callback)
            if not self._listeners[event_type]:
                del self._listeners[event_type]

        if (
            event_type in self._once_listeners
            and callback in self._once_listeners[event_type]
        ):
            self._once_listeners[event_type].remove(callback)
            if not self._once_listeners[event_type]:
                del self._once_listeners[event_type]

    def subscribe_all(self, callback: Callable[[Any], None]) -> None:
        """Subscribes a wildcard observer that receives every emitted event."""
        if callback not in self._global_observers:
            self._global_observers.append(callback)

    def unsubscribe_all(self, callback: Callable[[Any], None]) -> None:
        """Detaches a previously registered wildcard observer."""
        if callback in self._global_observers:
            self._global_observers.remove(callback)

    def emit(self, event: Any, **kwargs: Any) -> None:
        """Broadcasts a typed event instance or named channel payload to listeners.

        Iterates over shallow copies of subscriber lists so listeners can safely
        subscribe or unsubscribe mid-dispatch, and isolates exceptions per callback
        so a single handler failure cannot break the main loop.
        """
        is_channel_str = isinstance(event, str)
        channel_key: Any = event if is_channel_str else type(event)
        label = event if is_channel_str else type(event).__name__
        observed_event = (
            f"{event} {kwargs}" if (is_channel_str and kwargs) else event
        )

        # Notify wildcard observers first (e.g., DebugManager telemetry log).
        for observer in list(self._global_observers):
            try:
                observer(observed_event)
            except Exception as exc:
                print(f"[EventBus] Global observer failed on {label}: {exc}")

        if channel_key in self._listeners:
            for callback in list(self._listeners[channel_key]):
                try:
                    _dispatch_callback(callback, event, kwargs)
                except Exception as exc:
                    print(f"[EventBus] Listener failed on {label}: {exc}")

        # Pop the one-time queue before invoking callbacks so re-entrant emissions
        # of the same event cannot trigger the same listener twice.
        if channel_key in self._once_listeners:
            callbacks = list(self._once_listeners[channel_key])
            del self._once_listeners[channel_key]
            for callback in callbacks:
                try:
                    _dispatch_callback(callback, event, kwargs)
                except Exception as exc:
                    print(f"[EventBus] One-time listener failed on {label}: {exc}")

    def clear(self, event_type: Optional[Any] = None) -> None:
        """Purges listeners for a specific event channel, or clears the entire broker."""
        if event_type is not None:
            self._listeners.pop(event_type, None)
            self._once_listeners.pop(event_type, None)
        else:
            self._listeners.clear()
            self._once_listeners.clear()
            self._global_observers.clear()

    def has_listeners(self, event_type: Any) -> bool:
        """Returns True if at least one persistent or one-time listener is bound."""
        return bool(
            self._listeners.get(event_type) or self._once_listeners.get(event_type)
        )