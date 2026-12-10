"""Diegetic CRT desktop OS shell, tab views, and modal dialogs."""

from .terminal_os import (
    TAB_BAR_Y_MAX,
    TAB_BAR_Y_MIN,
    TAB_REGIONS,
    TerminalOS,
)
from .terminal_session import GRADE_SCORES, TerminalSession

__all__ = [
    "TerminalOS",
    "TerminalSession",
    "GRADE_SCORES",
    "TAB_REGIONS",
    "TAB_BAR_Y_MIN",
    "TAB_BAR_Y_MAX",
]