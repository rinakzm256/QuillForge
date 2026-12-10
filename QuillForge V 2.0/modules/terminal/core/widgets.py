"""Reusable, stateful UI widgets and drawing helpers for TerminalOS views and modals.

Each interactive widget (`PillButton`, `ScrollList`, `TextInputField`) encapsulates
both its virtual-space input handling and its dual-pass rendering so callers never
have to duplicate hit-testing and drawing coordinates across `process_event()` and
`render()`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional, Tuple

import pygame

from .render_context import (
    CRT_GLASS_RECT,
    ColorRGB,
    RenderContext,
    fit_text,
    fit_trailing_text,
    get_font_cache,
    wrap_text,
)

__all__ = [
    "ButtonStyle",
    "BTN_PRIMARY",
    "BTN_DANGER",
    "BTN_NEUTRAL",
    "BTN_DISABLED",
    "BTN_CLOSE",
    "PillButton",
    "ScrollList",
    "TextInputField",
    "CrtTooltip",
    "draw_scrollbar",
]


@dataclass(frozen=True)
class ButtonStyle:
    """Color and typography palette for a `PillButton`."""

    bg_normal: ColorRGB
    bg_hover: ColorRGB
    border_color: ColorRGB
    text_color: ColorRGB = (255, 255, 255)
    font_role: str = "tab"


#: Standard emerald confirmation button style (`CONTINUE`, `SAVE`, `SUBMIT`).
BTN_PRIMARY = ButtonStyle(
    bg_normal=(46, 125, 50),
    bg_hover=(56, 142, 60),
    border_color=(20, 60, 25),
)

#: Crimson destructive action button style (`REPLACE OLDEST`, `CANCEL`).
BTN_DANGER = ButtonStyle(
    bg_normal=(145, 42, 42),
    bg_hover=(190, 55, 55),
    border_color=(255, 120, 120),
)

#: Slate neutral action button style (`KEEP ACTIVE`, `LOAD`).
BTN_NEUTRAL = ButtonStyle(
    bg_normal=(52, 64, 74),
    bg_hover=(75, 88, 98),
    border_color=(145, 168, 188),
)

#: Muted inactive button style used when `PillButton.enabled` is `False`.
BTN_DISABLED = ButtonStyle(
    bg_normal=(65, 75, 70),
    bg_hover=(65, 75, 70),
    border_color=(20, 60, 25),
    text_color=(130, 140, 135),
)

#: Compact `[X]` modal close button style.
BTN_CLOSE = ButtonStyle(
    bg_normal=(175, 50, 50),
    bg_hover=(220, 70, 70),
    border_color=(255, 120, 120),
)


class PillButton:
    """Interactive rounded pill button, chip, or badge in 320x180 virtual space.

    Attributes:
        rect: Hitbox rectangle in 320x180 virtual coordinates.
        label: Centered text string displayed inside the pill.
        on_click: Zero-argument callback invoked on left-click when `enabled` is `True`.
        style: Active `ButtonStyle` palette.
        disabled_style: Optional `ButtonStyle` rendered when `enabled` is `False`.
        enabled: Whether clicks and hover highlights are active.
        force_hover: Optional explicit override (`True`/`False`) for active/selected pills.
    """

    def __init__(
        self,
        rect: pygame.Rect,
        label: str,
        on_click: Optional[Callable[[], None]] = None,
        style: ButtonStyle = BTN_PRIMARY,
        disabled_style: Optional[ButtonStyle] = BTN_DISABLED,
        enabled: bool = True,
        force_hover: Optional[bool] = None,
    ) -> None:
        self.rect = rect
        self.label = label
        self.on_click = on_click
        self.style = style
        self.disabled_style = disabled_style
        self.enabled = enabled
        self.force_hover = force_hover

    def handle_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        """Handles left-click hit-testing and fires `on_click` if hit.

        Args:
            event: Incoming Pygame event.
            virtual_mouse_pos: Cursor `(mx, my)` in 320x180 virtual coordinates.

        Returns:
            `True` if the button consumed the click, `False` otherwise.
        """
        if not self.enabled or self.on_click is None:
            return False
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(virtual_mouse_pos):
                self.on_click()
                return True
        return False

    def render(self, surface: pygame.Surface, ctx: RenderContext) -> pygame.Rect:
        """Projects `self.rect` and draws the pill button with centered label.

        Args:
            surface: Target `pygame.Surface` to draw onto.
            ctx: Active `RenderContext`.

        Returns:
            Projected screen-space `pygame.Rect` of the rendered pill.
        """
        fonts = get_font_cache()
        active_style = (
            self.disabled_style
            if (not self.enabled and self.disabled_style is not None)
            else self.style
        )
        rect_s = ctx.project_rect(self.rect)
        is_hover = (
            self.force_hover
            if self.force_hover is not None
            else (self.enabled and self.rect.collidepoint(ctx.mouse_pos))
        )
        bg = active_style.bg_hover if is_hover else active_style.bg_normal

        pygame.draw.rect(surface, bg, rect_s, border_radius=ctx.inner_radius)
        pygame.draw.rect(
            surface,
            active_style.border_color,
            rect_s,
            width=ctx.border_w,
            border_radius=ctx.inner_radius,
        )

        font = fonts.get(active_style.font_role, ctx)
        fitted = fit_text(self.label, font, max(8, rect_s.width - ctx.sw(3)), ellipsis=False)
        txt_surf = font.render(fitted, ctx.antialias, active_style.text_color)
        tx = rect_s.x + (rect_s.width - txt_surf.get_width()) // 2
        ty = rect_s.y + (rect_s.height - txt_surf.get_height()) // 2 + ctx.pixel_y_nudge
        surface.blit(txt_surf, (tx, ty))
        return rect_s


def draw_scrollbar(
    surface: pygame.Surface,
    ctx: RenderContext,
    virtual_track_rect: pygame.Rect,
    visible_span: float,
    total_span: float,
    scroll_offset: float,
    *,
    track_color: ColorRGB = (40, 50, 65),
    thumb_color: ColorRGB = (120, 144, 156),
) -> None:
    """Renders a proportional vertical scrollbar track and thumb when content overflows.

    Args:
        surface: Target `pygame.Surface` to draw onto.
        ctx: Active `RenderContext`.
        virtual_track_rect: Scrollbar track bounds in 320x180 virtual coordinates.
        visible_span: Viewport height (in virtual pixels or lines).
        total_span: Total scrollable content height (in matching units).
        scroll_offset: Current scroll position (`0` to `total_span - visible_span`).
        track_color: Track background RGB color.
        thumb_color: Thumb indicator RGB color.
    """
    if total_span <= visible_span or total_span <= 0:
        return

    track_s = ctx.project_rect(virtual_track_rect)
    radius = max(1, track_s.width // 2)
    pygame.draw.rect(surface, track_color, track_s, border_radius=radius)

    min_thumb = 12 if ctx.high_res else 6
    thumb_h = max(min_thumb, int(track_s.height * (visible_span / total_span)))
    max_scroll = max(1.0, total_span - visible_span)
    scroll_pct = max(0.0, min(1.0, scroll_offset / max_scroll))
    thumb_y = track_s.y + int((track_s.height - thumb_h) * scroll_pct)

    pygame.draw.rect(
        surface,
        thumb_color,
        (track_s.x, thumb_y, track_s.width, thumb_h),
        border_radius=radius,
    )


class ScrollList:
    """Clipped, mousewheel-scrollable vertical list with row hit-testing and scrollbar.

    Attributes:
        rect: Clipped viewport bounds in 320x180 virtual coordinates.
        item_height: Row pitch (height + spacing) in virtual pixels.
        track_rect: Optional scrollbar track bounds in virtual coordinates.
        row_gap: Vertical gap (in virtual pixels) subtracted from each row's hitbox.
        scroll_offset: Current vertical scroll offset in virtual pixels.
    """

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
        """Returns the maximum valid `scroll_offset` for `item_count` rows."""
        return max(0, (item_count * self.item_height) - self.rect.height)

    def clamp(self, item_count: int) -> None:
        """Clamps `scroll_offset` within `[0, max_scroll(item_count)]`."""
        self.scroll_offset = max(0, min(self.max_scroll(item_count), self.scroll_offset))

    def reset(self) -> None:
        """Resets vertical scroll position back to the top."""
        self.scroll_offset = 0

    def handle_scroll(self, event: pygame.event.Event, item_count: int) -> bool:
        """Updates `scroll_offset` from `MOUSEWHEEL` or legacy mouse buttons 4/5.

        Args:
            event: Incoming Pygame event.
            item_count: Total number of items currently in the list.

        Returns:
            `True` if a scroll event was consumed, `False` otherwise.
        """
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
        self, virtual_mouse_pos: Tuple[int, int], item_count: int
    ) -> Optional[int]:
        """Returns the zero-based row index at `virtual_mouse_pos`, or `None`.

        Args:
            virtual_mouse_pos: Cursor `(mx, my)` in 320x180 virtual coordinates.
            item_count: Total number of items currently in the list.

        Returns:
            Clicked item index `0 <= i < item_count`, or `None` if outside rows.
        """
        if not self.rect.collidepoint(virtual_mouse_pos):
            return None

        row_h = max(1, self.item_height - self.row_gap)
        for i in range(item_count):
            item_y = self.rect.y + (i * self.item_height) - self.scroll_offset
            item_rect = pygame.Rect(self.rect.x, item_y, self.rect.width, row_h)
            if item_rect.collidepoint(virtual_mouse_pos):
                return i
        return None

    def render_items(
        self,
        surface: pygame.Surface,
        ctx: RenderContext,
        item_count: int,
        draw_row: Callable[[pygame.Surface, pygame.Rect, int, bool], None],
        *,
        empty_text: Optional[str] = None,
        empty_color: ColorRGB = (140, 155, 165),
        show_scrollbar: bool = True,
        track_color: ColorRGB = (40, 50, 65),
        thumb_color: ColorRGB = (120, 144, 156),
    ) -> None:
        """Renders visible rows onto a clipped subsurface plus an optional scrollbar.

        Args:
            surface: Target `pygame.Surface` to draw onto.
            ctx: Active `RenderContext`.
            item_count: Total number of items in the list.
            draw_row: Callback `(clip_surface, local_row_rect, index, is_hovered)` invoked
                for each visible row.
            empty_text: Placeholder message drawn when `item_count == 0`.
            empty_color: Foreground color for `empty_text`.
            show_scrollbar: Whether to draw a vertical scrollbar when items overflow.
            track_color: Scrollbar track RGB color.
            thumb_color: Scrollbar thumb RGB color.
        """
        self.clamp(item_count)
        fonts = get_font_cache()
        list_s = ctx.project_rect(self.rect)
        clip_surf = pygame.Surface(list_s.size, pygame.SRCALPHA)

        if item_count == 0:
            if empty_text:
                body_font = fonts.get("body", ctx)
                empty_surf = body_font.render(empty_text, ctx.antialias, empty_color)
                clip_surf.blit(empty_surf, (ctx.sw(4), ctx.sh(4)))
        else:
            row_vh = max(1, self.item_height - self.row_gap)
            row_sh = ctx.sh(row_vh)
            list_hovered = self.rect.collidepoint(ctx.mouse_pos)

            for i in range(item_count):
                vy_pos = (i * self.item_height) - self.scroll_offset
                if -self.item_height <= vy_pos <= self.rect.height:
                    item_vrect = pygame.Rect(
                        self.rect.x, self.rect.y + vy_pos, self.rect.width, row_vh
                    )
                    is_hovered = list_hovered and item_vrect.collidepoint(ctx.mouse_pos)
                    local_rect = pygame.Rect(0, ctx.sh(vy_pos), list_s.width, row_sh)
                    draw_row(clip_surf, local_rect, i, is_hovered)

        surface.blit(clip_surf, list_s.topleft)

        if show_scrollbar:
            draw_scrollbar(
                surface,
                ctx,
                self.track_rect,
                visible_span=self.rect.height,
                total_span=item_count * self.item_height,
                scroll_offset=self.scroll_offset,
                track_color=track_color,
                thumb_color=thumb_color,
            )


class TextInputField:
    """Single-line sanitized text input with blinking caret and trailing clipping.

    Attributes:
        rect: Input box bounds in 320x180 virtual coordinates.
        value: Current raw text string.
        max_length: Maximum permitted character count.
        char_filter: Predicate `(char) -> bool` restricting accepted characters.
        on_change: Optional callback invoked whenever `value` mutates.
        on_submit: Optional callback invoked when `RETURN` or `KP_ENTER` is pressed.
    """

    def __init__(
        self,
        rect: pygame.Rect,
        initial_value: str = "",
        max_length: int = 30,
        char_filter: Optional[Callable[[str], bool]] = None,
        on_change: Optional[Callable[[str], None]] = None,
        on_submit: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.rect = rect
        self.value = initial_value
        self.max_length = max_length
        self.char_filter = char_filter or (lambda c: c.isalnum() or c in ("_", "-", " "))
        self.on_change = on_change
        self.on_submit = on_submit

    @property
    def is_valid(self) -> bool:
        """Returns `True` when `value` contains at least one non-whitespace character."""
        return bool(self.value.strip())

    def handle_event(self, event: pygame.event.Event) -> bool:
        """Processes `KEYDOWN` (backspace/enter) and `TEXTINPUT` events.

        Args:
            event: Incoming Pygame event.

        Returns:
            `True` if the input field handled the event, `False` otherwise.
        """
        if event.type == pygame.KEYDOWN:
            if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                if self.on_submit is not None:
                    self.on_submit(self.value)
                return True
            if event.key == pygame.K_BACKSPACE:
                if self.value:
                    self.value = self.value[:-1]
                    if self.on_change is not None:
                        self.on_change(self.value)
                return True

        elif event.type == pygame.TEXTINPUT:
            sanitized = "".join(c for c in event.text if self.char_filter(c))
            remaining = self.max_length - len(self.value)
            if remaining > 0 and sanitized:
                self.value += sanitized[:remaining]
            if self.on_change is not None:
                self.on_change(self.value)
            return True

        return False

    def render(
        self,
        surface: pygame.Surface,
        ctx: RenderContext,
        *,
        bg_color: ColorRGB = (15, 20, 28),
        valid_border: ColorRGB = (0, 200, 150),
        invalid_border: ColorRGB = (210, 70, 70),
        text_color: ColorRGB = (245, 245, 245),
        blink_cursor: bool = True,
    ) -> pygame.Rect:
        """Projects `self.rect` and renders the input frame, text, and blinking cursor.

        Args:
            surface: Target `pygame.Surface` to draw onto.
            ctx: Active `RenderContext`.
            bg_color: Interior fill color of the input field.
            valid_border: Outline color when `self.is_valid` is `True`.
            invalid_border: Outline color when `self.is_valid` is `False`.
            text_color: Foreground color of the input text and cursor.
            blink_cursor: Whether to append a blinking `"_"` cursor.

        Returns:
            Projected screen-space `pygame.Rect` of the input field.
        """
        fonts = get_font_cache()
        input_s = ctx.project_rect(self.rect)
        border_color = valid_border if self.is_valid else invalid_border

        pygame.draw.rect(surface, bg_color, input_s, border_radius=ctx.inner_radius)
        pygame.draw.rect(
            surface, border_color, input_s, width=ctx.border_w, border_radius=ctx.inner_radius
        )

        display_str = self.value
        if blink_cursor and (pygame.time.get_ticks() // 400) % 2 == 0:
            display_str += "_"

        font = fonts.get("body", ctx)
        inner_pad = ctx.sw(4)
        visible_txt = fit_trailing_text(
            display_str, font, max(12, input_s.width - (inner_pad * 2))
        )
        txt_surf = font.render(visible_txt, ctx.antialias, text_color)
        ty = input_s.y + (input_s.height - txt_surf.get_height()) // 2 + ctx.pixel_y_nudge
        surface.blit(txt_surf, (input_s.x + inner_pad, ty))
        return input_s


class CrtTooltip:
    """Drop-shadowed parchment popup clamped inside `CRT_GLASS_RECT`."""

    @staticmethod
    def render(
        surface: pygame.Surface,
        ctx: RenderContext,
        anchor_virtual: Tuple[int, int],
        title: str,
        subtitle: str,
        primary_text: str,
        secondary_text: str,
        *,
        box_w: int = 152,
        border_color: ColorRGB = (46, 125, 50),
        title_color: ColorRGB = (20, 60, 25),
        secondary_color: ColorRGB = (130, 55, 25),
    ) -> None:
        """Draws a parchment detail card near `anchor_virtual` clamped to CRT bounds.

        Args:
            surface: Target `pygame.Surface` to draw onto.
            ctx: Active `RenderContext`.
            anchor_virtual: Cursor `(vx, vy)` anchor in 320x180 virtual coordinates.
            title: Bold header line at the top of the card.
            subtitle: Muted metadata line beneath `title`.
            primary_text: Wrapped body text below the divider.
            secondary_text: Accent footer note (flavor quote or unlock requirement).
            box_w: Card width in 320x180 virtual pixels.
            border_color: Card outline RGB color.
            title_color: Header foreground RGB color.
            secondary_color: Footer foreground RGB color.
        """
        fonts = get_font_cache()
        title_font = fonts.get("bold", ctx)
        sub_font = fonts.get("small", ctx)
        body_font = fonts.get("body", ctx)

        pad_s = ctx.sw(5)
        inner_w_s = max(20, ctx.sw(box_w) - (pad_s * 2))

        primary_lines = wrap_text(primary_text, body_font, inner_w_s)
        secondary_lines = wrap_text(secondary_text, sub_font, inner_w_s)

        line_h_body_v = body_font.get_linesize() / max(0.1, ctx.scale)
        line_h_sub_v = sub_font.get_linesize() / max(0.1, ctx.scale)
        box_h = int(
            24
            + (len(primary_lines) * line_h_body_v)
            + (len(secondary_lines) * line_h_sub_v)
        )

        vx = anchor_virtual[0] + 6
        vy = anchor_virtual[1] + 6
        if vx + box_w > CRT_GLASS_RECT.right - 2:
            vx = anchor_virtual[0] - box_w - 6
        if vy + box_h > CRT_GLASS_RECT.bottom - 2:
            vy = anchor_virtual[1] - box_h - 6
        vx = max(CRT_GLASS_RECT.left + 2, min(vx, CRT_GLASS_RECT.right - box_w - 2))
        vy = max(CRT_GLASS_RECT.top + 2, min(vy, CRT_GLASS_RECT.bottom - box_h - 2))

        card_s = ctx.project_rect(pygame.Rect(vx, vy, box_w, box_h))
        shadow_offset = max(2, int(1.2 * ctx.scale)) if ctx.high_res else 2

        pygame.draw.rect(
            surface,
            (15, 20, 25),
            card_s.move(shadow_offset, shadow_offset),
            border_radius=ctx.inner_radius,
        )
        pygame.draw.rect(surface, (252, 248, 238), card_s, border_radius=ctx.inner_radius)
        pygame.draw.rect(
            surface, border_color, card_s, width=ctx.border_w, border_radius=ctx.inner_radius
        )

        cy = card_s.y + ctx.sh(3.5)
        t_surf = title_font.render(fit_text(title, title_font, inner_w_s), ctx.antialias, title_color)
        surface.blit(t_surf, (card_s.x + pad_s, cy))
        cy += title_font.get_linesize()

        s_surf = sub_font.render(fit_text(subtitle, sub_font, inner_w_s), ctx.antialias, (85, 95, 100))
        surface.blit(s_surf, (card_s.x + pad_s, cy))
        cy += sub_font.get_linesize() + ctx.sh(1.5)

        pygame.draw.line(
            surface,
            (205, 198, 185),
            (card_s.x + pad_s, cy),
            (card_s.right - pad_s, cy),
            width=ctx.divider_w,
        )
        cy += ctx.sh(2.5)

        for line in primary_lines:
            surface.blit(body_font.render(line, ctx.antialias, (35, 40, 45)), (card_s.x + pad_s, cy))
            cy += body_font.get_linesize()

        cy += ctx.sh(1.5)
        for line in secondary_lines:
            surface.blit(sub_font.render(line, ctx.antialias, secondary_color), (card_s.x + pad_s, cy))
            cy += sub_font.get_linesize()