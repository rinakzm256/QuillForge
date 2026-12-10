"""Headless index-preserving text wrapper and manuscript buffer model."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Protocol, Tuple, Union, runtime_checkable

__all__ = [
    "SupportsTextSize",
    "TextMeasurer",
    "wrap_text_with_indices",
    "ManuscriptBuffer",
]


@runtime_checkable
class SupportsTextSize(Protocol):
    """Structural protocol satisfied by font objects exposing ``size(text) -> (w, h)``."""

    def size(self, text: str) -> Tuple[int, int]:
        ...


TextMeasurer = Union[SupportsTextSize, Callable[[str], int]]


def _measure_width(measurer: TextMeasurer, text: str) -> int:
    """Returns horizontal pixel/character width for ``text`` using ``measurer``."""
    if hasattr(measurer, "size"):
        return int(measurer.size(text)[0])  # type: ignore[union-attr]
    return int(measurer(text))  # type: ignore[operator]


def wrap_text_with_indices(
    text: str,
    measurer: TextMeasurer,
    max_width: int,
) -> List[Dict[str, Any]]:
    """Wraps ``text`` into width-bounded lines while preserving source character indices.

    Each returned dictionary has the shape:
        ``{"text": str, "start_idx": int, "end_idx": int}``
    where ``text[start_idx:end_idx]`` matches the visual line's characters and single
    space or newline delimiters account for ``+1`` index steps between consecutive lines.
    """
    lines: List[Dict[str, Any]] = []
    paragraphs: List[Tuple[str, int]] = []
    curr_idx = 0

    for paragraph in text.split("\n"):
        paragraphs.append((paragraph, curr_idx))
        curr_idx += len(paragraph) + 1

    for p_str, p_start in paragraphs:
        if not p_str:
            lines.append({"text": "", "start_idx": p_start, "end_idx": p_start})
            continue

        words = p_str.split(" ")
        line_words: List[str] = []
        line_start = p_start

        for word in words:
            test_line = " ".join(line_words + [word])
            if _measure_width(measurer, test_line) <= max_width or not line_words:
                line_words.append(word)
            else:
                line_text = " ".join(line_words)
                lines.append(
                    {
                        "text": line_text,
                        "start_idx": line_start,
                        "end_idx": line_start + len(line_text),
                    }
                )
                line_words = [word]
                line_start = line_start + len(line_text) + 1

        if line_words:
            line_text = " ".join(line_words)
            lines.append(
                {
                    "text": line_text,
                    "start_idx": line_start,
                    "end_idx": line_start + len(line_text),
                }
            )

    return lines if lines else [{"text": "", "start_idx": 0, "end_idx": 0}]


class ManuscriptBuffer:
    """Owns manuscript text, caret/scroll state, cached line wrapping, and clipboard hooks."""

    _clipboard_getter: Optional[Callable[[], str]] = None
    _clipboard_setter: Optional[Callable[[str], None]] = None
    _fallback_clipboard: str = ""

    def __init__(self) -> None:
        self.text: str = ""
        self.cursor_index: int = 0
        self.scroll_offset: int = 0
        self._text_dirty: bool = True
        self._cached_lines: List[Dict[str, Any]] = []

    # ------------------------------------------------------------------
    # Pluggable Clipboard Bridge (Wired by UI Layer at Boot)
    # ------------------------------------------------------------------

    @classmethod
    def configure_clipboard(
        cls,
        getter: Optional[Callable[[], str]],
        setter: Optional[Callable[[str], None]],
    ) -> None:
        """Registers platform clipboard read/write callbacks from the UI tier."""
        cls._clipboard_getter = getter
        cls._clipboard_setter = setter

    @classmethod
    def get_clipboard_text(cls) -> str:
        """Reads plain text from the registered clipboard adapter (or fallback buffer)."""
        if cls._clipboard_getter is not None:
            return cls._clipboard_getter()
        return cls._fallback_clipboard

    @classmethod
    def set_clipboard_text(cls, text: str) -> None:
        """Writes plain text to the registered clipboard adapter (or fallback buffer)."""
        cls._fallback_clipboard = text
        if cls._clipboard_setter is not None:
            cls._clipboard_setter(text)

    # ------------------------------------------------------------------
    # Text Mutation & Wrap Cache Management
    # ------------------------------------------------------------------

    def mark_dirty(self) -> None:
        """Marks the cached wrapped-line list stale so the next lookup recomputes it."""
        self._text_dirty = True

    def set_text(self, new_text: str) -> None:
        """Replaces ``self.text`` and invalidates the cached wrapped-line list."""
        self.text = new_text
        self._text_dirty = True

    def insert_text(self, snippet: str) -> None:
        """Inserts ``snippet`` at ``self.cursor_index`` and advances the caret."""
        self.set_text(
            self.text[: self.cursor_index] + snippet + self.text[self.cursor_index :]
        )
        self.cursor_index += len(snippet)

    def backspace(self) -> None:
        """Deletes the single character immediately before ``self.cursor_index``."""
        if self.cursor_index > 0:
            self.set_text(
                self.text[: self.cursor_index - 1] + self.text[self.cursor_index :]
            )
            self.cursor_index -= 1

    def delete(self) -> None:
        """Deletes the single character immediately after ``self.cursor_index``."""
        if self.cursor_index < len(self.text):
            self.set_text(
                self.text[: self.cursor_index] + self.text[self.cursor_index + 1 :]
            )

    def insert_newline(self) -> None:
        """Inserts a newline character (``\\n``) at ``self.cursor_index``."""
        self.insert_text("\n")

    def get_word_count(self, text: Optional[str] = None) -> int:
        """Counts whitespace-delimited words in ``text`` (or ``self.text`` if omitted)."""
        target_text = text if text is not None else self.text
        return len(target_text.strip().split())

    def get_wrapped_lines(
        self,
        measurer: TextMeasurer,
        max_width: int,
    ) -> List[Dict[str, Any]]:
        """Returns cached wrapped lines, recomputing only when marked dirty."""
        if self._text_dirty:
            self._cached_lines = wrap_text_with_indices(self.text, measurer, max_width)
            self._text_dirty = False
        return self._cached_lines

    # ------------------------------------------------------------------
    # 2D Caret Geometry & Viewport Scrolling
    # ------------------------------------------------------------------

    def get_cursor_line_and_x(
        self,
        measurer: TextMeasurer,
        lines: List[Dict[str, Any]],
    ) -> Tuple[int, int, int]:
        """Resolves ``(line_idx, column, x_offset)`` for ``self.cursor_index``."""
        for line_idx, line in enumerate(lines):
            if line["start_idx"] <= self.cursor_index <= line["end_idx"]:
                col = self.cursor_index - line["start_idx"]
                x_offset = _measure_width(measurer, line["text"][:col])
                return line_idx, col, x_offset
            if (
                line_idx < len(lines) - 1
                and line["end_idx"] < self.cursor_index < lines[line_idx + 1]["start_idx"]
            ):
                col = len(line["text"])
                x_offset = _measure_width(measurer, line["text"])
                return line_idx, col, x_offset

        if lines:
            last = lines[-1]
            col = len(last["text"])
            return len(lines) - 1, col, _measure_width(measurer, last["text"])
        return 0, 0, 0

    def move_cursor_vertically(
        self,
        measurer: TextMeasurer,
        lines: List[Dict[str, Any]],
        direction: int,
    ) -> int:
        """Computes the nearest character index one visual row up (-1) or down (+1)."""
        line_idx, _, current_x = self.get_cursor_line_and_x(measurer, lines)
        target_line_idx = line_idx + direction

        if target_line_idx < 0:
            return 0
        if target_line_idx >= len(lines):
            return lines[-1]["end_idx"] if lines else 0

        target_line = lines[target_line_idx]
        best_col = 0
        best_diff = float("inf")

        for col in range(len(target_line["text"]) + 1):
            x = _measure_width(measurer, target_line["text"][:col])
            diff = abs(x - current_x)
            if diff < best_diff:
                best_diff = diff
                best_col = col

        return target_line["start_idx"] + best_col

    def click_to_cursor_idx(
        self,
        measurer: TextMeasurer,
        click_x: int,
        click_line_idx: int,
        lines: List[Dict[str, Any]],
        scale_factor: float = 1.0,
    ) -> int:
        """Maps a paper click ``(click_x, click_line_idx)`` to the closest character index."""
        if not lines:
            return 0
        target_x = click_x * scale_factor
        click_line_idx = max(0, min(click_line_idx, len(lines) - 1))
        target_line = lines[click_line_idx]

        best_col = 0
        best_diff = float("inf")
        for col in range(len(target_line["text"]) + 1):
            x = _measure_width(measurer, target_line["text"][:col])
            diff = abs(x - target_x)
            if diff < best_diff:
                best_diff = diff
                best_col = col

        return target_line["start_idx"] + best_col

    def auto_scroll_to_cursor(
        self,
        measurer: TextMeasurer,
        max_visible_lines: int,
        lines: List[Dict[str, Any]],
    ) -> None:
        """Adjusts ``self.scroll_offset`` so the active caret line stays visible."""
        cursor_line_idx, _, _ = self.get_cursor_line_and_x(measurer, lines)

        if cursor_line_idx < self.scroll_offset:
            self.scroll_offset = cursor_line_idx
        elif cursor_line_idx >= self.scroll_offset + max_visible_lines:
            self.scroll_offset = cursor_line_idx - max_visible_lines + 1

        max_scroll = max(0, len(lines) - max_visible_lines)
        self.scroll_offset = max(0, min(self.scroll_offset, max_scroll))