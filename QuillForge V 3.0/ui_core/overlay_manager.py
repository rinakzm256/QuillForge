"""Unified LIFO overlay and modal stack manager."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Tuple

import pygame

from ui_core.frame_context import FrameContext

__all__ = ["OverlayEntry", "OverlayManager"]


@dataclass
class OverlayEntry:
    """Tracks a pushed overlay layer and its optional lookup key."""

    layer: Any
    key: Optional[str] = None


class OverlayManager:
    """Manages active UI overlays and modals in a strict last-in, first-out stack.

    When at least one overlay is on the stack, ``process_event`` routes input
    exclusively to the topmost overlay and returns True so underlying gameplay
    systems never receive leaked clicks or keystrokes.
    """

    def __init__(self) -> None:
        self._stack: List[OverlayEntry] = []

    @property
    def is_active(self) -> bool:
        """Returns True if at least one active overlay is currently open."""
        self._prune_closed()
        return bool(self._stack)

    @property
    def top(self) -> Optional[Any]:
        """Returns the topmost active overlay layer, or None if the stack is empty."""
        self._prune_closed()
        return self._stack[-1].layer if self._stack else None

    def _prune_closed(self) -> None:
        """Removes any overlay whose ``is_open`` flag has transitioned to False."""
        self._stack = [
            entry for entry in self._stack if getattr(entry.layer, "is_open", True)
        ]

    def contains(self, key: str) -> bool:
        """Returns True if an active overlay with ``key`` is currently on the stack."""
        self._prune_closed()
        return any(entry.key == key for entry in self._stack)

    def get(self, key: str) -> Optional[Any]:
        """Retrieves the active overlay registered under ``key``, or None."""
        self._prune_closed()
        for entry in reversed(self._stack):
            if entry.key == key:
                return entry.layer
        return None

    def push(self, layer: Any, key: Optional[str] = None) -> Any:
        """Pushes ``layer`` onto the top of the overlay stack.

        If ``key`` is provided and already exists in the stack, its previous entry
        is replaced at the top of the stack so duplicates never accumulate.
        """
        if key is not None:
            self._stack = [entry for entry in self._stack if entry.key != key]
        else:
            self._stack = [entry for entry in self._stack if entry.layer is not layer]

        self._stack.append(OverlayEntry(layer=layer, key=key))
        return layer

    def pop(self, key: Optional[str] = None) -> Optional[Any]:
        """Pops the topmost overlay, or removes the entry matching ``key``."""
        self._prune_closed()
        if not self._stack:
            return None

        if key is None:
            return self._stack.pop().layer

        for idx in range(len(self._stack) - 1, -1, -1):
            if self._stack[idx].key == key:
                return self._stack.pop(idx).layer

        return None

    def remove(self, layer: Any) -> bool:
        """Removes a specific overlay instance from the stack if present."""
        before = len(self._stack)
        self._stack = [entry for entry in self._stack if entry.layer is not layer]
        return len(self._stack) < before

    def clear(self) -> None:
        """Removes all overlays from the stack."""
        self._stack.clear()

    def update(self, dt: float) -> None:
        """Advances per-frame animations on all active overlays."""
        self._prune_closed()
        for entry in list(self._stack):
            if hasattr(entry.layer, "update"):
                entry.layer.update(dt)

    def process_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> bool:
        """Routes input to the topmost active overlay and blocks lower layers."""
        top_layer = self.top
        if top_layer is None:
            return False

        if hasattr(top_layer, "process_event"):
            top_layer.process_event(event, virtual_mouse_pos)

        self._prune_closed()
        return True

    def draw(self, frame: FrameContext) -> None:
        """Renders active overlays bottom-to-top in a single FrameContext pass."""
        self._prune_closed()
        for entry in self._stack:
            if hasattr(entry.layer, "draw"):
                entry.layer.draw(frame)