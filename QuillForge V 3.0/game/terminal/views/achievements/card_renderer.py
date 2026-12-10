"""Project card and CRT-clamped hover detail tooltip renderers for Community Progress."""

from __future__ import annotations

from dataclasses import dataclass
from typing import List, Tuple

import pygame

from game.terminal.views.achievements.catalog_sync import ProjectDisplayData
from ui_core.font_cache import fit_text, get_font_cache, wrap_text
from ui_core.frame_context import ColorRGB, FrameContext

__all__ = [
    "CommunityPalette",
    "DEFAULT_COMMUNITY_PALETTE",
    "render_project_card",
    "render_project_tooltip",
]


@dataclass(frozen=True)
class CommunityPalette:
    """Notebook ink colors used across Community Progress cards and tooltips."""

    title: ColorRGB = (20, 60, 25)
    desc: ColorRGB = (70, 80, 85)
    unlocked: ColorRGB = (46, 125, 50)
    locked: ColorRGB = (130, 130, 130)


DEFAULT_COMMUNITY_PALETTE = CommunityPalette()


def _card_style_for_status(
    status: str, is_hovered: bool
) -> Tuple[ColorRGB, ColorRGB, ColorRGB, str, ColorRGB]:
    """Returns ``(card_bg, border_col, badge_bg, badge_text, badge_fg)`` for a card state."""
    if status == "COMPLETED":
        return (
            (220, 244, 226) if is_hovered else (232, 248, 236),
            (46, 125, 50),
            (46, 125, 50),
            "OK",
            (255, 255, 255),
        )
    if status == "ACCEPTED":
        return (
            (255, 244, 218) if is_hovered else (254, 249, 235),
            (205, 148, 36),
            (218, 155, 32),
            "ACT",
            (255, 255, 255),
        )
    if status == "AVAILABLE":
        return (
            (238, 247, 240) if is_hovered else (247, 251, 248),
            (120, 165, 132),
            (72, 130, 92),
            "NEW",
            (255, 255, 255),
        )
    return (
        (230, 232, 230) if is_hovered else (236, 237, 235),
        (182, 186, 182),
        (165, 170, 168),
        "LCK",
        (255, 255, 255),
    )


def render_project_card(
    frame: FrameContext,
    v_card_rect: pygame.Rect,
    info: ProjectDisplayData,
    is_hovered: bool,
    palette: CommunityPalette = DEFAULT_COMMUNITY_PALETTE,
) -> None:
    """Renders a single 4-state community project card with badge, readout, and progress bar."""
    target = frame.target
    fonts = get_font_cache()
    f_body = fonts.get("small", frame)
    f_bold = fonts.get("bold", frame)
    f_title = fonts.get("heading", frame)
    f_status = fonts.get("bold", frame)

    radius = max(3, int(1.5 * frame.scale)) if frame.high_res else 2
    title_y_off = max(2, int(1.6 * frame.scale)) if frame.high_res else 2
    desc_y_off = frame.sh(9.0) if frame.high_res else 9
    bar_y_off = frame.sh(16.5) if frame.high_res else 16
    bar_h = max(3, frame.sh(2.0)) if frame.high_res else 2
    bar_radius = max(1, bar_h // 2) if frame.high_res else 0

    card_rect = frame.project_rect(v_card_rect)
    status = info.status
    card_bg, border_col, badge_bg, badge_text, badge_fg = _card_style_for_status(
        status, is_hovered
    )

    pygame.draw.rect(target, card_bg, card_rect, border_radius=radius)
    pygame.draw.rect(
        target,
        border_col,
        card_rect,
        width=frame.border_w,
        border_radius=radius,
    )

    # Left status badge
    badge_w = frame.sw(18) if frame.high_res else 16
    badge_h = max(8, card_rect.height - (frame.sh(5) if frame.high_res else 4))
    badge_x = card_rect.x + (frame.sw(2.5) if frame.high_res else 2)
    badge_y = card_rect.y + (card_rect.height - badge_h) // 2
    badge_rect = pygame.Rect(badge_x, badge_y, badge_w, badge_h)
    pygame.draw.rect(target, badge_bg, badge_rect, border_radius=radius)

    badge_surf = f_bold.render(badge_text, frame.antialias, badge_fg)
    target.blit(
        badge_surf,
        (
            badge_rect.centerx - badge_surf.get_width() // 2,
            badge_rect.centery - badge_surf.get_height() // 2,
        ),
    )

    # Right-aligned funding / lock status readout
    if status == "COMPLETED":
        prog_str = "FUNDED"
        prog_col = palette.unlocked
    elif status == "ACCEPTED":
        prog_str = f"${info.invested:,}/${info.goal:,}"
        prog_col = (180, 120, 20)
    elif status == "AVAILABLE":
        prog_str = f"${info.goal:,}"
        prog_col = (75, 110, 95)
    else:
        prog_str = f"LOCKED (T{info.tier})"
        prog_col = palette.locked

    prog_surf = f_status.render(prog_str, frame.antialias, prog_col)
    right_margin = frame.sw(3.5) if frame.high_res else 3
    prog_x = card_rect.right - right_margin - prog_surf.get_width()
    target.blit(prog_surf, (prog_x, card_rect.y + title_y_off))

    # Project title
    text_x = badge_rect.right + (frame.sw(3.5) if frame.high_res else 3)
    max_title_w = max(12, prog_x - text_x - (frame.sw(3) if frame.high_res else 2))
    title_col = (
        palette.unlocked
        if status == "COMPLETED"
        else (palette.locked if status == "LOCKED" else palette.title)
    )
    title_txt = fit_text(info.title, f_title, max_title_w, ellipsis=True)
    target.blit(
        f_title.render(title_txt, frame.antialias, title_col),
        (text_x, card_rect.y + title_y_off),
    )

    # Subtitle line (lock reason if gated, otherwise project description)
    max_desc_w = max(12, card_rect.right - right_margin - text_x)
    subtitle_raw = (
        info.lock_reason if (status == "LOCKED" and info.lock_reason) else info.desc
    )
    subtitle_col = (145, 95, 70) if status == "LOCKED" else palette.desc
    desc_txt = fit_text(subtitle_raw, f_body, max_desc_w, ellipsis=True)
    target.blit(
        f_body.render(desc_txt, frame.antialias, subtitle_col),
        (text_x, card_rect.y + desc_y_off),
    )

    # Bottom horizontal funding progress bar
    bar_x = text_x
    bar_w = max(12, card_rect.right - right_margin - bar_x)
    bar_y = min(card_rect.bottom - bar_h - 2, card_rect.y + bar_y_off)
    bar_bg_rect = pygame.Rect(bar_x, bar_y, bar_w, bar_h)
    pygame.draw.rect(
        target, (212, 222, 214), bar_bg_rect, border_radius=bar_radius
    )

    ratio = 1.0 if status == "COMPLETED" else min(1.0, max(0.0, info.invested / float(info.goal)))
    fill_w = int(bar_w * ratio)
    if fill_w > 0:
        fill_col = (46, 125, 50) if status == "COMPLETED" else (218, 155, 32)
        pygame.draw.rect(
            target,
            fill_col,
            pygame.Rect(bar_x, bar_y, fill_w, bar_h),
            border_radius=bar_radius,
        )


def render_project_tooltip(
    frame: FrameContext,
    info: ProjectDisplayData,
    screen_bounds: pygame.Rect,
    palette: CommunityPalette = DEFAULT_COMMUNITY_PALETTE,
) -> None:
    """Renders a CRT-clamped hover popup with lifecycle status, lock gates, and perks."""
    target = frame.target
    fonts = get_font_cache()
    f_tip_title = fonts.get("heading", frame)
    f_tip_body = fonts.get("small", frame)

    pad = frame.sw(4.5) if frame.high_res else 4
    tooltip_w = frame.sw(152) if frame.high_res else 148
    inner_w = max(24, tooltip_w - (pad * 2))

    title_h = f_tip_title.get_height() + (
        max(2, int(0.8 * frame.scale)) if frame.high_res else 1
    )
    line_h = f_tip_body.get_height() + (
        max(1, int(0.5 * frame.scale)) if frame.high_res else 1
    )
    div_pad_top = max(2, int(0.8 * frame.scale)) if frame.high_res else 1
    div_pad_bot = max(3, int(1.2 * frame.scale)) if frame.high_res else 2
    perk_gap = max(2, int(1.0 * frame.scale)) if frame.high_res else 2

    status = info.status
    notice_lines: List[str] = []
    notice_color: ColorRGB = (150, 85, 55)

    if status == "LOCKED" and info.lock_reason:
        notice_lines = wrap_text(info.lock_reason, f_tip_body, inner_w)
        notice_color = (165, 65, 55)
    elif status == "AVAILABLE":
        notice_lines = wrap_text(
            "Visit the town sponsor to accept and fund this project.",
            f_tip_body,
            inner_w,
        )
        notice_color = (60, 115, 85)

    wrapped_desc = wrap_text(info.desc, f_tip_body, inner_w)
    perk_label = (
        f"{info.perk_name}: {info.perk}"
        if info.perk_name and info.perk
        else (info.perk or info.perk_name)
    )
    perk_prefix = "Active Perk: " if status == "COMPLETED" else "Reward Perk: "
    wrapped_perk = (
        wrap_text(f"{perk_prefix}{perk_label}", f_tip_body, inner_w)
        if perk_label
        else []
    )

    # Compute dynamic popup height from wrapped sections
    tooltip_h = (pad * 2) + title_h + line_h + div_pad_top + frame.divider_w + div_pad_bot
    if notice_lines:
        tooltip_h += (len(notice_lines) * line_h) + perk_gap
    tooltip_h += len(wrapped_desc) * line_h
    if wrapped_perk:
        tooltip_h += perk_gap + (len(wrapped_perk) * line_h)

    # Anchor near virtual cursor and clamp inside inner CRT glass bezel
    smx = frame.sx(frame.mouse_pos[0])
    smy = frame.sy(frame.mouse_pos[1])
    px = smx + (frame.sw(6) if frame.high_res else 8)
    py = smy + (frame.sh(6) if frame.high_res else 8)

    min_x = frame.sx(screen_bounds.left + 2)
    max_x = frame.sx(screen_bounds.right - 2)
    min_y = frame.sy(screen_bounds.top + 2)
    max_y = frame.sy(screen_bounds.bottom - 2)

    if px + tooltip_w > max_x:
        px = smx - tooltip_w - (frame.sw(5) if frame.high_res else 6)
    if py + tooltip_h > max_y:
        py = smy - tooltip_h - (frame.sh(5) if frame.high_res else 6)

    px = max(min_x, min(px, max_x - tooltip_w))
    py = max(min_y, min(py, max_y - tooltip_h))

    box_rect = pygame.Rect(px, py, tooltip_w, tooltip_h)
    shadow_offset = max(2, int(0.8 * frame.scale)) if frame.high_res else 1

    shadow_surf = pygame.Surface(box_rect.size, pygame.SRCALPHA)
    shadow_surf.fill((0, 0, 0, 115))
    target.blit(shadow_surf, (px + shadow_offset, py + shadow_offset))

    pygame.draw.rect(target, (252, 250, 242), box_rect, border_radius=frame.inner_radius)
    pygame.draw.rect(
        target,
        (20, 60, 25),
        box_rect,
        width=frame.border_w,
        border_radius=frame.inner_radius,
    )

    cx = px + pad
    cy = py + pad

    # Project title header
    fitted_title = fit_text(info.title, f_tip_title, inner_w, ellipsis=True)
    target.blit(
        f_tip_title.render(fitted_title, frame.antialias, palette.title),
        (cx, cy),
    )
    cy += title_h

    # Tier & lifecycle status subtitle
    if status == "COMPLETED":
        status_line = f"Tier {info.tier} | Status: FUNDED"
        status_color = palette.unlocked
    elif status == "ACCEPTED":
        status_line = (
            f"Tier {info.tier} | Funded: ${info.invested:,}/${info.goal:,}"
        )
        status_color = (180, 120, 20)
    elif status == "AVAILABLE":
        status_line = f"Tier {info.tier} | Goal: ${info.goal:,} (Unaccepted)"
        status_color = (75, 110, 95)
    else:
        status_line = f"Tier {info.tier} | Status: LOCKED"
        status_color = palette.locked

    target.blit(
        f_tip_body.render(status_line, frame.antialias, status_color),
        (cx, cy),
    )
    cy += line_h + div_pad_top

    # Horizontal divider
    pygame.draw.line(
        target,
        (180, 200, 185),
        (cx, cy),
        (px + tooltip_w - pad, cy),
        width=frame.divider_w,
    )
    cy += div_pad_bot

    # Lock gate / acceptance notice
    if notice_lines:
        for n_line in notice_lines:
            target.blit(
                f_tip_body.render(n_line, frame.antialias, notice_color),
                (cx, cy),
            )
            cy += line_h
        cy += perk_gap

    # Description & bonus perk lines
    for d_line in wrapped_desc:
        target.blit(
            f_tip_body.render(d_line, frame.antialias, palette.desc),
            (cx, cy),
        )
        cy += line_h

    if wrapped_perk:
        cy += perk_gap
        for p_line in wrapped_perk:
            target.blit(
                f_tip_body.render(p_line, frame.antialias, (0, 100, 150)),
                (cx, cy),
            )
            cy += line_h