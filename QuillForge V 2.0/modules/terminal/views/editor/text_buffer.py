"""Index-preserving text wrapper and manuscript buffer model for `EditorView`.

`text_buffer.py` encapsulates pure string storage, 2D caret navigation, click-to-index
hit-testing, viewport scroll clamping, and system clipboard I/O via `pygame.scrap`.
By mapping every wrapped visual line back to its `[start_idx, end_idx]` slice in the
raw `text` string, `ManuscriptBuffer` guarantees that insertions, deletions, and mouse
clicks stay exact across soft-wrapped lines and explicit paragraph breaks.

EventBus Subscriptions / Emissions:
    None (pure state and geometry model owned by `EditorView`).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import pygame

__all__ = ["wrap_text_with_indices", "ManuscriptBuffer"]


def wrap_text_with_indices(
    text: str, font: pygame.font.Font, max_width: int
) -> List[Dict[str, Any]]:
    """Wraps `text` into pixel-bounded lines while preserving source character indices.

    Each returned dictionary has the shape:
        `{"text": str, "start_idx": int, "end_idx": int}`
    where `text[start_idx:end_idx]` matches the visual line's characters and single space
    or newline separators account for `+1` index steps between consecutive lines.

    Args:
        text: Raw multi-line manuscript or prompt string.
        font: `pygame.font.Font` used to measure rendered line width.
        max_width: Maximum horizontal line width in pixels.

    Returns:
        Non-empty list of wrapped line metadata dictionaries.
    """
    lines: List[Dict[str, Any]] = []
    paragraphs: List[Tuple[str, int]] = []
    curr_idx = 0

    for p in text.split("\n"):
        paragraphs.append((p, curr_idx))
        # Account for the '\n' delimiter separating consecutive paragraphs.
        curr_idx += len(p) + 1

    for p_str, p_start in paragraphs:
        if not p_str:
            lines.append({"text": "", "start_idx": p_start, "end_idx": p_start})
            continue

        words = p_str.split(" ")
        line_words: List[str] = []
        line_start = p_start

        for w in words:
            test_line = " ".join(line_words + [w])
            # Always accept the first word on a line even if it exceeds `max_width`
            # so a single long token never stalls wrapping.
            if font.size(test_line)[0] <= max_width or not line_words:
                line_words.append(w)
            else:
                line_text = " ".join(line_words)
                lines.append({
                    "text": line_text,
                    "start_idx": line_start,
                    "end_idx": line_start + len(line_text),
                })
                line_words = [w]
                # Advance past the soft-wrapped space character (+1) into the next line.
                line_start = line_start + len(line_text) + 1

        if line_words:
            line_text = " ".join(line_words)
            lines.append({
                "text": line_text,
                "start_idx": line_start,
                "end_idx": line_start + len(line_text),
            })

    return lines if lines else [{"text": "", "start_idx": 0, "end_idx": 0}]


class ManuscriptBuffer:
    """Owns manuscript text, caret/scroll state, cached line wrapping, and clipboard I/O.

    Attributes:
        text: Full manuscript string.
        cursor_index: Zero-based character insertion index (`0 <= cursor_index <= len(text)`).
        scroll_offset: Index of the topmost visible wrapped line.
    """

    def __init__(self) -> None:
        """Initializes an empty manuscript buffer with an invalidated wrap cache."""
        self.text: str = ""
        self.cursor_index: int = 0
        self.scroll_offset: int = 0
        self._text_dirty: bool = True
        self._cached_lines: List[Dict[str, Any]] = []

    # ======================================================================
    # Text Mutation & Cache Management
    # ======================================================================

    def mark_dirty(self) -> None:
        """Marks the cached wrapped-line list stale so the next lookup recomputes it."""
        self._text_dirty = True

    def set_text(self, new_text: str) -> None:
        """Replaces `self.text` and invalidates the cached wrapped-line list."""
        self.text = new_text
        self._text_dirty = True

    def insert_text(self, snippet: str) -> None:
        """Inserts `snippet` at `self.cursor_index` and advances the caret."""
        self.set_text(
            self.text[: self.cursor_index] + snippet + self.text[self.cursor_index :]
        )
        self.cursor_index += len(snippet)

    def backspace(self) -> None:
        """Deletes the single character immediately before `self.cursor_index`."""
        if self.cursor_index > 0:
            self.set_text(
                self.text[: self.cursor_index - 1] + self.text[self.cursor_index :]
            )
            self.cursor_index -= 1

    def delete(self) -> None:
        """Deletes the single character immediately after `self.cursor_index`."""
        if self.cursor_index < len(self.text):
            self.set_text(
                self.text[: self.cursor_index] + self.text[self.cursor_index + 1 :]
            )

    def insert_newline(self) -> None:
        """Inserts a newline character (`\\n`) at `self.cursor_index`."""
        self.insert_text("\n")

    def get_word_count(self, text: Optional[str] = None) -> int:
        """Counts whitespace-delimited words in `text` (or `self.text` if omitted)."""
        target_text = text if text is not None else self.text
        return len(target_text.strip().split())

    def get_wrapped_lines(
        self, font: pygame.font.Font, max_width: int
    ) -> List[Dict[str, Any]]:
        """Returns cached wrapped lines, recomputing only when marked dirty.

        Args:
            font: Active wrapping `pygame.font.Font`.
            max_width: Maximum line width in the font's pixel space.

        Returns:
            Cached or freshly wrapped line metadata dictionaries.
        """
        if self._text_dirty:
            self._cached_lines = wrap_text_with_indices(self.text, font, max_width)
            self._text_dirty = False
        return self._cached_lines

    # ======================================================================
    # 2D Caret Geometry & Viewport Scrolling
    # ======================================================================

    def get_cursor_line_and_x(
        self, font: pygame.font.Font, lines: List[Dict[str, Any]]
    ) -> Tuple[int, int, int]:
        """Resolves `(line_idx, column, pixel_x_offset)` for `self.cursor_index`.

        Args:
            font: Active wrapping `pygame.font.Font`.
            lines: Wrapped line metadata dictionaries from `get_wrapped_lines`.

        Returns:
            Tuple of `(line_idx, col_offset, x_offset_px)`.
        """
        for line_idx, line in enumerate(lines):
            if line["start_idx"] <= self.cursor_index <= line["end_idx"]:
                col = self.cursor_index - line["start_idx"]
                x_offset = font.size(line["text"][:col])[0]
                return line_idx, col, x_offset
            # Handle caret positioned on the separator gap between a soft-wrapped line
            # and the following line (`end_idx < cursor_index < next.start_idx`).
            if (
                line_idx < len(lines) - 1
                and line["end_idx"] < self.cursor_index < lines[line_idx + 1]["start_idx"]
            ):
                col = len(line["text"])
                x_offset = font.size(line["text"])[0]
                return line_idx, col, x_offset

        if lines:
            last = lines[-1]
            col = len(last["text"])
            return len(lines) - 1, col, font.size(last["text"])[0]
        return 0, 0, 0

    def move_cursor_vertically(
        self, font: pygame.font.Font, lines: List[Dict[str, Any]], direction: int
    ) -> int:
        """Computes the nearest character index one visual row up (`-1`) or down (`+1`).

        Args:
            font: Active wrapping `pygame.font.Font`.
            lines: Wrapped line metadata dictionaries.
            direction: `-1` to move up one row, `+1` to move down one row.

        Returns:
            Target character index in `self.text`.
        """
        line_idx, _, current_x = self.get_cursor_line_and_x(font, lines)
        target_line_idx = line_idx + direction

        if target_line_idx < 0:
            return 0
        if target_line_idx >= len(lines):
            return lines[-1]["end_idx"] if lines else 0

        target_line = lines[target_line_idx]
        best_col = 0
        best_diff = float("inf")

        for c in range(len(target_line["text"]) + 1):
            x = font.size(target_line["text"][:c])[0]
            diff = abs(x - current_x)
            if diff < best_diff:
                best_diff = diff
                best_col = c

        return target_line["start_idx"] + best_col

    def click_to_cursor_idx(
        self,
        font: pygame.font.Font,
        click_x: int,
        click_line_idx: int,
        lines: List[Dict[str, Any]],
        scale_factor: float = 1.0,
    ) -> int:
        """Maps a paper click `(click_x, click_line_idx)` to the closest character index.

        Args:
            font: Active wrapping `pygame.font.Font`.
            click_x: Horizontal click offset from the left text margin in virtual pixels.
            click_line_idx: Target wrapped line index (already adjusted for scroll offset).
            lines: Wrapped line metadata dictionaries.
            scale_factor: Ratio converting virtual `click_x` into `font`'s pixel space.

        Returns:
            Closest character index in `self.text`.
        """
        if not lines:
            return 0
        target_x = click_x * scale_factor
        click_line_idx = max(0, min(click_line_idx, len(lines) - 1))
        target_line = lines[click_line_idx]

        best_col = 0
        best_diff = float("inf")
        for c in range(len(target_line["text"]) + 1):
            x = font.size(target_line["text"][:c])[0]
            diff = abs(x - target_x)
            if diff < best_diff:
                best_diff = diff
                best_col = c

        return target_line["start_idx"] + best_col

    def auto_scroll_to_cursor(
        self,
        font: pygame.font.Font,
        max_visible_lines: int,
        lines: List[Dict[str, Any]],
    ) -> None:
        """Adjusts `self.scroll_offset` so the active caret line stays visible."""
        cursor_line_idx, _, _ = self.get_cursor_line_and_x(font, lines)

        if cursor_line_idx < self.scroll_offset:
            self.scroll_offset = cursor_line_idx
        elif cursor_line_idx >= self.scroll_offset + max_visible_lines:
            self.scroll_offset = cursor_line_idx - max_visible_lines + 1

        max_scroll = max(0, len(lines) - max_visible_lines)
        self.scroll_offset = max(0, min(self.scroll_offset, max_scroll))

    # ======================================================================
    # System Clipboard Helpers (`pygame.scrap`)
    # ======================================================================

    @staticmethod
    def get_clipboard_text() -> str:
        """Fetches plain text from the OS clipboard via `pygame.scrap`."""
        try:
            if not pygame.scrap.get_init():
                pygame.scrap.init()
            if hasattr(pygame.scrap, "get_text"):
                text = pygame.scrap.get_text()
                if text:
                    return text
            raw = pygame.scrap.get(pygame.SCRAP_TEXT)
            if raw:
                # Strip trailing C null terminators emitted by Windows/X11 clipboard backends.
                return raw.decode("utf-8", errors="ignore").replace("\x00", "")
        except Exception as e:
            print(f"[EditorView Warning] Failed to read clipboard: {e}")
        return ""

    @staticmethod
    def set_clipboard_text(text: str) -> None:
        """Writes UTF-8 plain text to the OS clipboard via `pygame.scrap`."""
        try:
            if not pygame.scrap.get_init():
                pygame.scrap.init()
            if hasattr(pygame.scrap, "put_text"):
                pygame.scrap.put_text(text)
            else:
                pygame.scrap.put(pygame.SCRAP_TEXT, text.encode("utf-8"))
        except Exception as e:
            print(f"[EditorView Warning] Failed to write clipboard: {e}")