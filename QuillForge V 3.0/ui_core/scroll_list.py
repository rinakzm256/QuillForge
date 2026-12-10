"""Clipped scrollable vertical list widget and proportional scrollbar helper."""

from __future__ import annotations

from typing import Callable, Optional, Tuple

import pygame

from ui_core.frame_context import ColorRGB, FrameContext, get_font_cache

__all__ = ["draw_scrollbar", "ScrollList"]


def draw_scrollbar(
    frame: FrameContext,
    virtual_track_rect: pygame.Rect,
    visible_span: float,
    total_span: float,
    scroll_offset: float,
    *,
    track_color: ColorRGB = (40, 50, 65),
    thumb_color: ColorRGB = (120, 144, 156),
) -> None:
    """Draws a proportional vertical scrollbar track and thumb when content overflows."""
    if total_span <= visible_span or total_span <= 0:
        return

    target = frame.target
    track_s = frame.project_rect(virtual_track_rect)
    radius = max(1, track_s.width // 2)
    pygame.draw.rect(target, track_color, track_s, border_radius=radius)

    min_thumb = 12 if frame.high_res else 6
    thumb_h = max(min_thumb, int(track_s.height * (visible_span / total_span)))
    max_scroll = max(1.0, total_span - visible_span)
    scroll_pct = max(0.0, min(1.0, scroll_offset / max_scroll))
    thumb_y = track_s.y + int((track_s.height - thumb_h) * scroll_pct)

    pygame.draw.rect(
        target,
        thumb_color,
        (track_s.x, thumb_y, track_s.width, thumb_h),
        border_radius=radius,
    )


class ScrollList:
    """Clipped, mousewheel-scrollable vertical list with row hit-testing and scrollbar."""

    def __init__(
        self,
        rect: pygame.Rect,
        item_height: int,
        track_rect: Optional[pygame.Rect] = None,
        row_gap: int = 2,
    ) -> None:
        self.rect = rect
        self.item_height = item_height
        self.track_rect = track_rect or pygame.Rect(rect.right + 3, rect.y, 3, rect.height)
        self.row_gap = row_gap
        self.scroll_offset: int = 0

    def max_scroll(self, item_count: int) -> int:
        """Returns the maximum valid ``scroll_offset`` for ``item_count`` rows."""
        return max(0, (item_count * self.item_height) - self.rect.height)

    def clamp(self, item_count: int) -> None:
        """Clamps ``scroll_offset`` within ``[0, max_scroll(item_count)]``."""
        self.scroll_offset = max(0, min(self.max_scroll(item_count), self.scroll_offset))

    def reset(self) -> None:
        """Resets vertical scroll position back to the top."""
        self.scroll_offset = 0

    def handle_scroll(self, event: pygame.event.Event, item_count: int) -> bool:
        """Updates ``scroll_offset`` from MOUSEWHEEL or mouse buttons 4 and 5."""
        upper = self.max_scroll(item_count)
        if event.type == pygame.MOUSEWHEEL:
            self.scroll_offset = max(
                0, min(upper, self.scroll_offset - (event.y * self.item_height))
            )
            return True

        if event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 4:
                self.scroll_offset = max(0, self.scroll_offset - (self.item_height * 2))
                return True
            if event.button == 5:
                self.scroll_offset = min(upper, self.scroll_offset + (self.item_height * 2))
                return True

        return False

    def get_clicked_index(
        self,
        virtual_mouse_pos: Tuple[int, int],
        item_count: int,
    ) -> Optional[int]:
        """Returns the zero-based row index at ``virtual_mouse_pos``, or None."""
        if not self.rect.collidepoint(virtual_mouse_pos):
            return None

        row_h = max(1, self.item_height - self.row_gap)
        for i in range(item_count):
            item_y = self.rect.y + (i * self.item_height) - self.scroll_offset
            item_rect = pygame.Rect(self.rect.x, item_y, self.rect.width, row_h)
            if item_rect.collidepoint(virtual_mouse_pos):
                return i

        return None

    def draw_items(
        self,
        frame: FrameContext,
        item_count: int,
        draw_row: Callable[[pygame.Surface, pygame.Rect, int, bool], None],
        *,
        empty_text: Optional[str] = None,
        empty_color: ColorRGB = (140, 155, 165),
        show_scrollbar: bool = True,
        track_color: ColorRGB = (40, 50, 65),
        thumb_color: ColorRGB = (120, 144, 156),
    ) -> None:
        """Renders visible rows onto a clipped subsurface plus an optional scrollbar."""
        self.clamp(item_count)
        target = frame.target
        fonts = get_font_cache()
        list_s = frame.project_rect(self.rect)
        clip_surf = pygame.Surface(list_s.size, pygame.SRCALPHA)

        if item_count == 0:
            if empty_text:
                body_font = fonts.get("body", frame)
                empty_surf = body_font.render(empty_text, frame.antialias, empty_color)
                clip_surf.blit(empty_surf, (frame.sw(4), frame.sh(4)))
        else:
            row_vh = max(1, self.item_height - self.row_gap)
            row_sh = frame.sh(row_vh)
            list_hovered = self.rect.collidepoint(frame.mouse_pos)

            for i in range(item_count):
                vy_pos = (i * self.item_height) - self.scroll_offset
                if -self.item_height <= vy_pos <= self.rect.height:
                    item_vrect = pygame.Rect(
                        self.rect.x, self.rect.y + vy_pos, self.rect.width, row_vh
                    )
                    is_hovered = list_hovered and item_vrect.collidepoint(frame.mouse_pos)
                    local_rect = pygame.Rect(0, frame.sh(vy_pos), list_s.width, row_sh)
                    draw_row(clip_surf, local_rect, i, is_hovered)

        target.blit(clip_surf, list_s.topleft)

        if show_scrollbar:
            draw_scrollbar(
                frame,
                self.track_rect,
                visible_span=self.rect.height,
                total_span=item_count * self.item_height,
                scroll_offset=self.scroll_offset,
                track_color=track_color,
                thumb_color=thumb_color,
            )