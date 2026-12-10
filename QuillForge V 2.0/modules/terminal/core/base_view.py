"""Abstract base class for CRT terminal tab views (`JobBoardView`, `EditorView`, `AchievementsView`).

`BaseTerminalView` enforces the dual-pass rendering interface expected by `TerminalOS`
and provides safe `EventBus` helper methods (`emit` and `subscribe`).
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable, Optional, Tuple

import pygame

from .render_context import RenderContext

__all__ = ["BaseTerminalView"]


class BaseTerminalView(ABC):
    """Abstract base class for primary CRT terminal tab views.

    Attributes:
        event_bus: Optional central pub/sub event bus.
    """

    def __init__(self, event_bus: Optional[Any] = None) -> None:
        self.event_bus = event_bus

    def emit(self, event_name: str, **kwargs: Any) -> None:
        """Safely emits a keyword-argument payload onto `self.event_bus`."""
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(event_name, **kwargs)

    def subscribe(self, event_name: str, handler: Callable[..., Any]) -> None:
        """Safely registers an `EventBus` subscriber handler."""
        if self.event_bus and hasattr(self.event_bus, "subscribe"):
            self.event_bus.subscribe(event_name, handler)

    def update(self, dt: float) -> None:
        """Optional per-frame state update hook called by `TerminalOS.update(dt)`."""

    def process_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int] = (0, 0)
    ) -> bool:
        """Processes Pygame input events when this tab is active.

        Args:
            event: Incoming Pygame event.
            virtual_mouse_pos: Cursor `(mx, my)` in 320x180 virtual coordinates.

        Returns:
            `True` if the view consumed the event, `False` otherwise.
        """
        return False

    @abstractmethod
    def _draw(self, surface: pygame.Surface, ctx: RenderContext) -> None:
        """Renders the view onto `surface` using the provided `RenderContext`.

        Args:
            surface: Target `pygame.Surface` to draw onto.
            ctx: Active `RenderContext` (Pass 1 fallback or Pass 2 high-res).
        """

    def render_high_res(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
    ) -> None:
        """Pass 2: Projects crisp native-resolution typography/UI onto `surface`."""
        self._draw(
            surface,
            RenderContext.for_high_res(virtual_mouse_pos, scale, offset),
        )

    def render(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        """Pass 1: Fallback 320x180 render directly onto `surface`."""
        self._draw(surface, RenderContext.for_fallback(virtual_mouse_pos))