"""Right-column mode chips, action buttons, and debug badge renderer for EditorView."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from ui_core.button import (
    BTN_DANGER,
    BTN_PRIMARY,
    ButtonStyle,
    PillButton,
)
from ui_core.font_cache import fit_text, get_font_cache
from ui_core.frame_context import FrameContext

if TYPE_CHECKING:
    from game.terminal.views.editor.editor_view import EditorView

__all__ = [
    "BTN_NEW",
    "BTN_CHIP_ACTIVE",
    "BTN_CHIP_INACTIVE",
    "BTN_SPECIAL_ACTIVE",
    "BTN_SPECIAL_INACTIVE",
    "render_editor_sidebar",
]

#: Teal action button style for starting a new draft.
BTN_NEW = ButtonStyle(
    bg_normal=(42, 108, 128),
    bg_hover=(52, 132, 156),
    border_color=(20, 52, 64),
)

#: Active emerald work-mode chip style ([ FREE ] and standard slots 1..3).
BTN_CHIP_ACTIVE = ButtonStyle(
    bg_normal=(46, 125, 50),
    bg_hover=(46, 125, 50),
    border_color=(20, 60, 25),
    text_color=(255, 255, 255),
)

#: Inactive sage-gray work-mode chip style.
BTN_CHIP_INACTIVE = ButtonStyle(
    bg_normal=(210, 220, 215),
    bg_hover=(222, 232, 227),
    border_color=(20, 60, 25),
    text_color=(40, 55, 50),
)

#: Active amber-gold chip style for the dedicated NPC Special Commission slot.
BTN_SPECIAL_ACTIVE = ButtonStyle(
    bg_normal=(196, 132, 24),
    bg_hover=(196, 132, 24),
    border_color=(110, 68, 8),
    text_color=(255, 255, 255),
)

#: Inactive warm parchment-gold chip style for the dedicated Special Commission slot.
BTN_SPECIAL_INACTIVE = ButtonStyle(
    bg_normal=(242, 224, 178),
    bg_hover=(248, 234, 196),
    border_color=(155, 110, 32),
    text_color=(92, 58, 12),
)


def render_editor_sidebar(frame: FrameContext, view: EditorView) -> None:
    """Renders the right control column (mode chips, action buttons, and F12 badge)."""
    target = frame.target
    fonts = get_font_cache()
    tab_font = fonts.get("tab", frame)

    # 1. Section Header
    col_sx = frame.sx(view.col_x)
    col_sw = frame.sw(view.col_w)
    hdr_surf = tab_font.render("WORK MODE", frame.antialias, (50, 65, 60))
    hdr_x = col_sx + (col_sw - hdr_surf.get_width()) // 2
    hdr_y = frame.oy + int(44.5 * frame.scale) if frame.high_res else 45
    target.blit(hdr_surf, (hdr_x, hdr_y))

    # 2. Free-Writing Mode Chip (y=51..59)
    is_free_active = view.active_contract is None
    PillButton(
        rect=view.free_chip_rect,
        label="[ FREE ]",
        style=BTN_CHIP_ACTIVE if is_free_active else BTN_CHIP_INACTIVE,
        force_hover=False,
    ).draw(frame)

    # 3. Dedicated NPC Special Commission Chip (y=60..68)
    if view.special_contract is not None:
        client_name = str(
            view.special_contract.get("npc_name")
            or view.special_contract.get("publisher")
            or "Special"
        )
        max_chip_px = max(12, frame.sw(view.col_w) - frame.sw(3))
        sp_label = fit_text(f"*{client_name}", tab_font, max_chip_px, ellipsis=True)
        PillButton(
            rect=view.special_chip_rect,
            label=sp_label,
            style=(
                BTN_SPECIAL_ACTIVE
                if view.special_slot_selected
                else BTN_SPECIAL_INACTIVE
            ),
            force_hover=False,
        ).draw(frame)

    # 4. Standard Publisher Contract Chips (slots 0..2, y=69..95)
    max_chip_px = max(12, frame.sw(view.col_w) - frame.sw(3))
    for i, contract_item in enumerate(view.active_contracts):
        pub_name = str(contract_item.get("publisher", f"Job {i + 1}"))
        chip_label = fit_text(
            f"{i + 1}.{pub_name}", tab_font, max_chip_px, ellipsis=True
        )
        is_selected = view.active_contract_index == i
        PillButton(
            rect=view._get_contract_chip_rect(i),
            label=chip_label,
            style=BTN_CHIP_ACTIVE if is_selected else BTN_CHIP_INACTIVE,
            force_hover=False,
        ).draw(frame)

    # 5. Horizontal Divider (y=96)
    div_y = frame.sy(96)
    pygame.draw.line(
        target,
        (180, 195, 185),
        (col_sx, div_y),
        (col_sx + col_sw - 1, div_y),
        width=frame.divider_w,
    )

    # 6. Action Buttons (NEW, LOAD, SAVE, and conditional SUBMIT / ABANDON)
    PillButton(rect=view.new_btn_rect, label="NEW", style=BTN_NEW).draw(frame)
    PillButton(rect=view.load_btn_rect, label="LOAD", style=BTN_PRIMARY).draw(frame)
    PillButton(rect=view.save_btn_rect, label="SAVE", style=BTN_PRIMARY).draw(frame)

    if view.active_contract is not None:
        PillButton(rect=view.submit_btn_rect, label="SUBMIT", style=BTN_PRIMARY).draw(
            frame
        )
        PillButton(rect=view.abandon_btn_rect, label="ABANDON", style=BTN_DANGER).draw(
            frame
        )

    # 7. F12 Debug Clipboard Indicator Badge
    if view.debug_copy_paste_enabled:
        dbg_s = frame.project_rect(view.debug_badge_rect)
        pygame.draw.rect(
            target, (180, 90, 0), dbg_s, border_radius=frame.inner_radius
        )
        pygame.draw.rect(
            target,
            (255, 140, 0),
            dbg_s,
            width=frame.border_w,
            border_radius=frame.inner_radius,
        )
        dbg_txt = tab_font.render("PASTE ON", frame.antialias, (255, 255, 255))
        dx = dbg_s.x + (dbg_s.width - dbg_txt.get_width()) // 2
        dy = (
            dbg_s.y
            + (dbg_s.height - dbg_txt.get_height()) // 2
            + frame.pixel_y_nudge
        )
        target.blit(dbg_txt, (dx, dy))