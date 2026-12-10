"""System clipboard adapter wrapping ``pygame.scrap`` for UI widgets."""

from __future__ import annotations

import pygame

__all__ = ["get_system_clipboard_text", "set_system_clipboard_text"]


def get_system_clipboard_text() -> str:
    """Fetches UTF-8 plain text from the OS clipboard via ``pygame.scrap``."""
    try:
        if not pygame.scrap.get_init():
            pygame.scrap.init()
        if hasattr(pygame.scrap, "get_text"):
            text = pygame.scrap.get_text()
            if text:
                return text
        raw = pygame.scrap.get(pygame.SCRAP_TEXT)
        if raw:
            return raw.decode("utf-8", errors="ignore").replace("\x00", "")
    except Exception as exc:
        print(f"[Clipboard Warning] Failed to read system clipboard: {exc}")
    return ""


def set_system_clipboard_text(text: str) -> None:
    """Writes UTF-8 plain text to the OS clipboard via ``pygame.scrap``."""
    try:
        if not pygame.scrap.get_init():
            pygame.scrap.init()
        if hasattr(pygame.scrap, "put_text"):
            pygame.scrap.put_text(text)
        else:
            pygame.scrap.put(pygame.SCRAP_TEXT, text.encode("utf-8"))
    except Exception as exc:
        print(f"[Clipboard Warning] Failed to write system clipboard: {exc}")