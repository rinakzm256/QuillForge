"""Ruled-notebook header, prompt, manuscript body, caret, and scrollbar renderer."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pygame

from domain.editor import wrap_text_with_indices
from ui_core.font_cache import fit_text, get_font_cache
from ui_core.frame_context import FrameContext
from ui_core.scroll_list import draw_scrollbar

if TYPE_CHECKING:
    from game.terminal.views.editor.editor_view import EditorView

__all__ = ["render_editor_paper"]


def _row_y(
    frame: FrameContext,
    view: EditorView,
    row_idx: int,
    font_obj: pygame.font.Font,
) -> int:
    """Computes baseline-aligned screen Y so glyph bottoms sit flush on ruled lines."""
    if not frame.high_res:
        return view.base_y + (row_idx * view.line_height) - 1

    top = frame.oy + int((view.base_y + row_idx * view.line_height) * frame.scale)
    row_h = view.line_height * frame.scale
    pad = max(0, int(row_h - font_obj.get_ascent() - (1.0 * frame.scale)))
    return top + pad


def render_editor_paper(
    frame: FrameContext,
    view: EditorView,
    active_font: pygame.font.Font,
    active_max_w: int,
) -> None:
    """Renders the notebook header, contract prompt, wrapped text, caret, and scrollbar."""
    target = frame.target
    fonts = get_font_cache()
    title_font = fonts.get("title", frame)
    bold_font = fonts.get("bold", frame)

    sx = frame.sx(view.start_x)
    right_anchor_x = frame.sx(view.start_x + view.max_editor_width)
    ms_start = view._get_ms_start()
    current_words = view.buffer.get_word_count()
    contract = view.active_contract

    # 1. Top Header Row (Row 0: y=44) & Contract Prompt Lines
    if contract is not None:
        is_special = bool(contract.get("is_special_job"))
        pub = str(contract.get("publisher", "Pulp"))
        genre = str(contract.get("genre", "Article")).split("/")[0].strip()
        w_target = contract.get("words", contract.get("min_words", 300))
        pay = contract.get("pay", 50)
        topic = str(contract.get("topic", contract.get("title", "General Prompt")))

        wc_color = (20, 125, 45) if current_words >= w_target else (90, 100, 110)
        wc_surf = bold_font.render(
            f"{current_words}/{w_target}w", frame.antialias, wc_color
        )
        wc_x = right_anchor_x - wc_surf.get_width()
        target.blit(wc_surf, (wc_x, _row_y(frame, view, 0, bold_font)))

        max_header_w = max(20, wc_x - sx - frame.sw(4))
        if is_special:
            npc_label = str(contract.get("npc_name") or pub)
            raw_header = f"[SPECIAL] {npc_label} | ${pay}"
            header_color = (140, 82, 10)
        else:
            raw_header = f"{pub} | {genre} | ${pay}"
            header_color = (20, 60, 25)

        header_str = fit_text(raw_header, title_font, max_header_w, ellipsis=True)
        header_surf = title_font.render(header_str, frame.antialias, header_color)
        target.blit(header_surf, (sx, _row_y(frame, view, 0, title_font)))

        prompt_lines = wrap_text_with_indices(
            f"Prompt: {topic}", active_font, active_max_w
        )
        max_prompt_rows = max(1, ms_start - 1)
        for i, p_line in enumerate(prompt_lines[:max_prompt_rows]):
            prompt_surf = active_font.render(
                p_line["text"], frame.antialias, (65, 80, 90)
            )
            target.blit(prompt_surf, (sx, _row_y(frame, view, i + 1, active_font)))
    else:
        mode_surf = title_font.render(
            "Mode: Free Writing", frame.antialias, (20, 60, 25)
        )
        target.blit(mode_surf, (sx, _row_y(frame, view, 0, title_font)))

        wc_surf = bold_font.render(
            f"Words: {current_words}", frame.antialias, (65, 80, 90)
        )
        wc_x = right_anchor_x - wc_surf.get_width()
        target.blit(wc_surf, (wc_x, _row_y(frame, view, 0, bold_font)))

    # 2. Wrapped Manuscript Body Rows
    lines = view.buffer.get_wrapped_lines(active_font, active_max_w)
    max_visible_lines = view._get_max_visible_lines(ms_start)
    total_lines = len(lines)
    max_scroll = max(0, total_lines - max_visible_lines)
    view.buffer.scroll_offset = max(0, min(view.buffer.scroll_offset, max_scroll))

    visible_lines = lines[
        view.buffer.scroll_offset : view.buffer.scroll_offset + max_visible_lines
    ]
    for idx, line_data in enumerate(visible_lines):
        current_line_idx = ms_start + idx
        txt_surf = active_font.render(
            line_data["text"], frame.antialias, (25, 25, 25)
        )
        target.blit(txt_surf, (sx, _row_y(frame, view, current_line_idx, active_font)))

    # 3. Blinking Caret (400 ms half-period cadence)
    cursor_line_idx, _, cursor_x_offset = view.buffer.get_cursor_line_and_x(
        active_font, lines
    )
    if (
        view.buffer.scroll_offset
        <= cursor_line_idx
        < view.buffer.scroll_offset + max_visible_lines
    ):
        if (pygame.time.get_ticks() // 400) % 2 == 0:
            visible_screen_line = ms_start + (
                cursor_line_idx - view.buffer.scroll_offset
            )
            cursor_blit_x = sx + cursor_x_offset
            if frame.high_res:
                row_h = view.line_height * frame.scale
                caret_w = max(2, int(0.5 * frame.scale))
                caret_h = max(8, min(int(row_h * 0.85), active_font.get_height()))
                cursor_blit_y = _row_y(frame, view, visible_screen_line, active_font)
            else:
                caret_w = 1
                caret_h = 5
                cursor_blit_y = view.base_y + (visible_screen_line * view.line_height)

            pygame.draw.rect(
                target,
                (20, 60, 25),
                (cursor_blit_x, cursor_blit_y, caret_w, caret_h),
            )

    # 4. Proportional Paper Scrollbar
    v_track_rect = pygame.Rect(
        view.scrollbar_x,
        view.base_y + (ms_start * view.line_height),
        3,
        max_visible_lines * view.line_height,
    )
    draw_scrollbar(
        frame,
        v_track_rect,
        visible_span=max_visible_lines,
        total_span=total_lines,
        scroll_offset=view.buffer.scroll_offset,
        track_color=(225, 215, 205),
        thumb_color=(110, 130, 120),
    )