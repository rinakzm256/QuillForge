"""Game-agnostic UI framework primitives for QuillForge 3.0."""

from ui_core.base_modal import (
    MODAL_THEME_DANGER,
    MODAL_THEME_PARCHMENT,
    MODAL_THEME_SLATE,
    MODAL_THEME_TEAL,
    BaseModal,
    ModalTheme,
)
from ui_core.base_view import BaseView
from ui_core.button import (
    BTN_CLOSE,
    BTN_DANGER,
    BTN_DISABLED,
    BTN_NEUTRAL,
    BTN_PRIMARY,
    ButtonStyle,
    PillButton,
)
from ui_core.font_cache import (
    FontCache,
    fit_text,
    fit_trailing_text,
    get_font_cache,
    wrap_text,
)
from ui_core.frame_context import (
    VIRTUAL_HEIGHT,
    VIRTUAL_WIDTH,
    ColorRGB,
    ColorRGBA,
    FrameContext,
)
from ui_core.overlay_manager import OverlayEntry, OverlayManager
from ui_core.scroll_list import ScrollList, draw_scrollbar
from ui_core.text_input import TextInputField
from ui_core.tooltip import CrtTooltip, TooltipCard

__all__ = [
    "VIRTUAL_WIDTH",
    "VIRTUAL_HEIGHT",
    "ColorRGB",
    "ColorRGBA",
    "FrameContext",
    "FontCache",
    "get_font_cache",
    "fit_text",
    "fit_trailing_text",
    "wrap_text",
    "ButtonStyle",
    "BTN_PRIMARY",
    "BTN_DANGER",
    "BTN_NEUTRAL",
    "BTN_DISABLED",
    "BTN_CLOSE",
    "PillButton",
    "ScrollList",
    "TextInputField",
    "TooltipCard",
    "CrtTooltip",
    "draw_scrollbar",
    "ModalTheme",
    "MODAL_THEME_SLATE",
    "MODAL_THEME_TEAL",
    "MODAL_THEME_DANGER",
    "MODAL_THEME_PARCHMENT",
    "BaseModal",
    "BaseView",
    "OverlayEntry",
    "OverlayManager",
]