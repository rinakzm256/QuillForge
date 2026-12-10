"""Headless manuscript editing buffer, line wrapper, and debug manuscript generator."""

from domain.editor.debug_autofill import (
    BASE_WORDS,
    GENRE_LEXICONS,
    generate_debug_manuscript,
)
from domain.editor.manuscript_buffer import (
    ManuscriptBuffer,
    SupportsTextSize,
    TextMeasurer,
    wrap_text_with_indices,
)

__all__ = [
    "SupportsTextSize",
    "TextMeasurer",
    "wrap_text_with_indices",
    "ManuscriptBuffer",
    "GENRE_LEXICONS",
    "BASE_WORDS",
    "generate_debug_manuscript",
]