"""Abstract base class for primary UI views hosted inside an overlay or window."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Optional, Tuple

import pygame

from ui_core.frame_context import FrameContext

__all__ = ["BaseView"]


class BaseView(ABC):
    """Base interface for interactive views managed by an overlay or tab container."""

    def __init__(self, event_bus: Optional[Any] = None) -> None:
        self.event_bus = event_bus

    def emit(self, event: Any, **kwargs: Any) -> None:
        """Dispatches a typed event object (or legacy event payload) via EventBus."""
        if self.event_bus is not None and hasattr(self.event_bus, "emit"):
            if kwargs:
                self.event_bus.emit(event, **kwargs)
            else:
                self.event_bus.emit(event)

    def subscribe(self, event_type: Any, handler: Callable[..., Any]) -> None:
        """Registers an EventBus listener if an EventBus is attached."""
        if self.event_bus is not None and hasattr(self.event_bus, "subscribe"):
            self.event_bus.subscribe(event_type, handler)

    def update(self, dt: float) -> None:
        """Advances per-frame view timers or animations."""

    def process_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> bool:
        """Handles Pygame input events while this view is active.

        Returns True if the view consumed the event, False otherwise.
        """
        return False

    @abstractmethod
    def draw(self, frame: FrameContext) -> None:
        """Renders the view in a single pass using the active FrameContext."""