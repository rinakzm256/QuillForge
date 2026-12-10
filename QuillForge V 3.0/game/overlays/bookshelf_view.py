"""Interactive portfolio bookshelf and manuscript reader overlay for QuillForge 3.0."""

from __future__ import annotations

import os
import sys
from typing import Any, Dict, List, Optional, Tuple

import pygame

from ui_core.font_cache import fit_text, get_font_cache
from ui_core.frame_context import VIRTUAL_HEIGHT, VIRTUAL_WIDTH, FrameContext

try:
    from engine.entity_factory import WorldActionTriggered
except ImportError:  # pragma: no cover - optional typed event bridge
    WorldActionTriggered = None  # type: ignore[assignment,misc]

__all__ = ["BookshelfView", "OVERLAY_KEY"]

OVERLAY_KEY = "bookshelf"

# Parchment & Ink Palette
COLOR_INK_DARK = (40, 32, 24)
COLOR_INK_BODY = (50, 45, 40)
COLOR_INK_MUTED = (95, 85, 75)
COLOR_INK_FAINT = (130, 120, 110)
COLOR_RULE = (180, 170, 150)
COLOR_CARD_SEL_FILL = (210, 200, 180, 95)
COLOR_CARD_SEL_BORDER = (150, 130, 100, 210)
COLOR_CARD_HOVER_FILL = (220, 210, 190, 65)
COLOR_CARD_HOVER_BORDER = (180, 160, 130, 185)
COLOR_CARD_IDLE_BORDER = (180, 160, 130, 45)
COLOR_BADGE_BG = (30, 22, 18, 210)
COLOR_BADGE_BORDER = (160, 120, 80, 210)
COLOR_BADGE_TEXT = (240, 210, 160)
COLOR_PAYOUT = (38, 120, 42)
COLOR_SCROLL_TRACK = (200, 190, 170, 110)
COLOR_SCROLL_THUMB = (140, 120, 100)

RANK_COLORS: Dict[str, Tuple[int, int, int]] = {
    "S": (200, 150, 20),
    "A": (30, 150, 50),
    "B": (40, 100, 180),
    "C": (180, 100, 30),
    "D": (180, 40, 40),
}


class BookshelfView:
    """High-resolution interactive Bookshelf overlay and manuscript reader view.

    Renders a two-page portfolio spread directly at native display resolution
    using ``assets/ui/overlays/portfolio.png`` (with a procedural parchment book
    fallback) while keeping typography crisp 1:1.
    """

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        game_state: Optional[Any] = None,
        overlay_manager: Optional[Any] = None,
    ) -> None:
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.game_state = game_state
        self.overlay_manager = overlay_manager

        self.is_open: bool = False
        self.scroll_offset: int = 0
        self.selected_work: Optional[Dict[str, Any]] = None
        self.reader_scroll_offset: int = 0

        # Background Asset Management
        self.bg_img_raw: Optional[pygame.Surface] = None
        self.img_load_failed: bool = False
        self.bg_aspect: float = 16.0 / 9.0
        self._scaled_bg_cache: Optional[Tuple[Tuple[int, int], pygame.Surface]] = None

        # Cached frame projection state for input coordinate alignment
        self._last_surface_size: Tuple[int, int] = (1280, 720)
        self._last_scale: float = 1.0
        self._last_offset: Tuple[int, int] = (0, 0)

        # Cached paragraph-wrapped manuscript lines: ((work_id, max_width), lines)
        self._wrap_cache_key: Optional[Tuple[str, int]] = None
        self._wrap_cache_lines: List[str] = []

        # High-legibility font suite via FontCache
        pygame.font.init()
        fonts = get_font_cache()
        self.font_header = fonts.get("Trebuchet MS", 18, bold=True)
        self.font_title = fonts.get("Trebuchet MS", 15, bold=True)
        self.font_body = fonts.get("Segoe UI", 13, bold=True)
        self.font_small = fonts.get("Segoe UI", 12)
        self.font_text = fonts.get("Georgia", 14)
        self.font_icon = fonts.get("Trebuchet MS", 18, bold=True)

        self._subscribe_events()

    # ------------------------------------------------------------------
    # EventBus Wiring
    # ------------------------------------------------------------------

    def _subscribe_events(self) -> None:
        if self.event_bus is None:
            return

        self.event_bus.subscribe("OPEN_ARCHIVE", self._on_open_archive)
        self.event_bus.subscribe("OPEN_BOOKSHELF", self._on_open_archive)
        self.event_bus.subscribe("CLOSE_BOOKSHELF", self._on_close)

        if WorldActionTriggered is not None:
            try:
                self.event_bus.subscribe(WorldActionTriggered, self._on_world_action)
            except Exception:
                pass

    def _on_world_action(self, event: Any = None, **kwargs: Any) -> None:
        action = str(getattr(event, "action", kwargs.get("action", ""))).upper()
        if action in ("OPEN_ARCHIVE", "OPEN_BOOKSHELF"):
            self.open()

    def _on_open_archive(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        self.open()

    def _on_close(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        self.close()

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    def open(self) -> None:
        self.is_open = True
        self.scroll_offset = 0
        self.selected_work = None
        self.reader_scroll_offset = 0
        self._wrap_cache_key = None

        if self.overlay_manager is not None and hasattr(self.overlay_manager, "push"):
            self.overlay_manager.push(self, key=OVERLAY_KEY)

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("BOOKSHELF_OPENED")

    def close(self) -> None:
        if not self.is_open:
            return
        self.is_open = False
        self.selected_work = None
        self._wrap_cache_key = None

        if self.overlay_manager is not None and hasattr(self.overlay_manager, "pop"):
            self.overlay_manager.pop(key=OVERLAY_KEY)

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("BOOKSHELF_CLOSED")

    def reset_scroll(self) -> None:
        self.scroll_offset = 0
        self.reader_scroll_offset = 0

    def update(self, dt: float) -> None:
        """Per-frame hook required by OverlayManager."""
        _ = dt

    # ------------------------------------------------------------------
    # Data Retrieval & Schema Normalization
    # ------------------------------------------------------------------

    def _fetch_published_works(self) -> List[Dict[str, Any]]:
        """Reads published works from GameState or SaveManager without DB coupling."""
        raw_items: List[Any] = []

        state = self.game_state
        if state is None and self.save_manager is not None:
            state = getattr(self.save_manager, "state", None)

        if state is not None and hasattr(state, "published_works"):
            raw_items = list(getattr(state, "published_works") or [])
        elif self.save_manager is not None and hasattr(
            self.save_manager, "get_published_works"
        ):
            raw_items = list(self.save_manager.get_published_works() or [])

        return [self._normalize_work(item, idx) for idx, item in enumerate(raw_items)]

    def _normalize_work(self, work: Any, index: int) -> Dict[str, Any]:
        """Normalizes a PublishedWork dataclass, dict, or legacy DB row tuple."""
        data: Dict[str, Any] = {
            "id": str(index),
            "title": "Untitled Work",
            "publisher": "Unknown",
            "genre": "General",
            "subgenre": "",
            "content": "(Empty Manuscript)",
            "payout": 0,
            "score": "C",
            "word_count": 0,
            "pub_date": "Unknown",
        }
        if not work:
            return data

        # Dict representation
        if isinstance(work, dict):
            data["id"] = str(work.get("id", index))
            data["title"] = work.get("title") or work.get("filename") or "Untitled Work"
            data["publisher"] = work.get("publisher", "Unknown")
            data["genre"] = work.get("genre", "General")
            data["subgenre"] = work.get("subgenre", "")
            data["content"] = work.get("content", "(Empty Manuscript)")
            data["payout"] = int(work.get("payout", 0) or 0)
            data["score"] = work.get("score", "C")
            data["word_count"] = int(work.get("word_count", 0) or 0)
            data["pub_date"] = str(work.get("pub_date", "Unknown"))
            return data

        # Tuple / Sequence representation (11-col or legacy 6-col schema)
        if isinstance(work, (tuple, list)):
            if len(work) >= 11:
                data["id"] = str(work[0])
                data["title"] = work[2] or work[1] or "Untitled Work"
                data["publisher"] = work[3] or "Unknown"
                data["genre"] = work[4] or "General"
                data["subgenre"] = work[5] or ""
                data["content"] = work[6] or "(Empty Manuscript)"
                data["payout"] = int(work[7] or 0)
                data["score"] = work[8] if work[8] is not None else "C"
                data["word_count"] = int(work[9] or 0)
                data["pub_date"] = str(work[10] or "Unknown")
            elif len(work) == 6:
                data["title"] = work[0] or "Untitled Work"
                data["publisher"] = work[1] or "Unknown"
                data["genre"] = work[2] or "General"
                data["content"] = work[3] or "(Empty Manuscript)"
                data["payout"] = int(work[4] or 0)
                data["pub_date"] = str(work[5] or "Unknown")
            elif len(work) > 0:
                data["title"] = str(work[0])
                if len(work) >= 5:
                    data["publisher"] = work[1] or "Unknown"
                    data["genre"] = work[2] or "General"
                    data["content"] = work[3] or "(Empty Manuscript)"
                    data["payout"] = int(work[4] or 0)
            return data

        # Domain dataclass / object (PublishedWork)
        data["id"] = str(getattr(work, "id", index))
        data["title"] = (
            getattr(work, "title", None)
            or getattr(work, "filename", None)
            or "Untitled Work"
        )
        data["publisher"] = getattr(work, "publisher", "Unknown") or "Unknown"
        data["genre"] = getattr(work, "genre", "General") or "General"
        data["subgenre"] = getattr(work, "subgenre", "") or ""
        data["content"] = (
            getattr(work, "content", "(Empty Manuscript)") or "(Empty Manuscript)"
        )
        data["payout"] = int(getattr(work, "payout", 0) or 0)
        data["score"] = getattr(work, "score", "C")
        data["word_count"] = int(getattr(work, "word_count", 0) or 0)
        data["pub_date"] = str(getattr(work, "pub_date", "Unknown") or "Unknown")
        return data

    # ------------------------------------------------------------------
    # Assets & Responsive Layout
    # ------------------------------------------------------------------

    @staticmethod
    def _resolve_asset_path(rel_path: str) -> str:
        """Resolves a relative asset path in PyInstaller's bundle or the project root."""
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            bundled = os.path.join(meipass, rel_path)
            if os.path.exists(bundled):
                return bundled
        if os.path.exists(rel_path):
            return rel_path
        base_dir = meipass or os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        return os.path.join(base_dir, rel_path)

    def _load_background(self) -> None:
        """Lazily loads the portfolio overlay sprite once a display surface exists."""
        if self.bg_img_raw is None and not self.img_load_failed:
            try:
                path = self._resolve_asset_path(
                    os.path.join("assets", "ui", "overlays", "portfolio.png")
                )
                self.bg_img_raw = pygame.image.load(path).convert_alpha()
                self.bg_aspect = (
                    self.bg_img_raw.get_width() / self.bg_img_raw.get_height()
                )
            except Exception as exc:
                print(
                    f"[BookshelfView] Warning: Failed to load portfolio background: {exc}"
                )
                self.img_load_failed = True

    def _get_layout(self, surface_size: Tuple[int, int]) -> Dict[str, pygame.Rect]:
        """Calculates aspect-preserving two-page spread rectangles on target surface."""
        self._load_background()

        sw, sh = surface_size
        pad = 40
        max_w = max(100, sw - pad)
        max_h = max(100, sh - pad)

        if max_w / max_h > self.bg_aspect:
            scaled_h = max_h
            scaled_w = int(scaled_h * self.bg_aspect)
        else:
            scaled_w = max_w
            scaled_h = int(scaled_w / self.bg_aspect)

        bx = (sw - scaled_w) // 2
        by = (sh - scaled_h) // 2

        bg_rect = pygame.Rect(bx, by, scaled_w, scaled_h)
        left_page_rect = pygame.Rect(
            bx + int(scaled_w * 0.06),
            by + int(scaled_h * 0.22),
            int(scaled_w * 0.42),
            int(scaled_h * 0.68),
        )
        right_page_rect = pygame.Rect(
            bx + int(scaled_w * 0.52),
            by + int(scaled_h * 0.12),
            int(scaled_w * 0.42),
            int(scaled_h * 0.78),
        )
        close_btn_rect = pygame.Rect(bg_rect.right - 36, bg_rect.y + 12, 32, 28)

        return {
            "bg": bg_rect,
            "left": left_page_rect,
            "right": right_page_rect,
            "close_btn": close_btn_rect,
        }

    def _resolve_screen_mouse(
        self,
        mouse_pos: Tuple[int, int],
        surface_size: Tuple[int, int],
        event: Optional[pygame.event.Event] = None,
    ) -> Tuple[int, int]:
        """Normalizes virtual (320x180) or window-space pointer coordinates to target pixels."""
        if event is not None and hasattr(event, "pos"):
            return int(event.pos[0]), int(event.pos[1])

        mx, my = int(mouse_pos[0]), int(mouse_pos[1])
        sw, _ = surface_size
        if (
            sw > VIRTUAL_WIDTH
            and self._last_scale > 1.0
            and 0 <= mx <= VIRTUAL_WIDTH
            and 0 <= my <= VIRTUAL_HEIGHT
        ):
            ox, oy = self._last_offset
            return (
                int(round(ox + mx * self._last_scale)),
                int(round(oy + my * self._last_scale)),
            )
        return mx, my

    # ------------------------------------------------------------------
    # Text & Rank Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _get_rank(score: Any) -> Tuple[str, Tuple[int, int, int]]:
        """Maps numeric or letter evaluation grades to rank letter and badge color."""
        if isinstance(score, str):
            score_str = score.upper().strip()
            if score_str in RANK_COLORS:
                return score_str, RANK_COLORS[score_str]

        try:
            val = float(score)
            if 0.0 < val <= 1.0:
                val *= 100.0
            numeric = int(val)
        except (ValueError, TypeError):
            numeric = 0

        if numeric >= 90:
            letter = "S"
        elif numeric >= 80:
            letter = "A"
        elif numeric >= 70:
            letter = "B"
        elif numeric >= 60:
            letter = "C"
        else:
            letter = "D"
        return letter, RANK_COLORS[letter]

    def _get_wrapped_manuscript(
        self, work: Dict[str, Any], max_width: int
    ) -> List[str]:
        """Wraps manuscript content while preserving explicit newline paragraph breaks."""
        cache_key = (str(work["id"]), max_width)
        if self._wrap_cache_key == cache_key:
            return self._wrap_cache_lines

        raw_text = str(work.get("content", "") or "")
        lines: List[str] = []
        for paragraph in raw_text.split("\n"):
            if not paragraph:
                lines.append("")
                continue
            words = paragraph.split(" ")
            curr_line: List[str] = []
            for word in words:
                candidate = " ".join(curr_line + [word])
                if self.font_text.size(candidate)[0] <= max_width or not curr_line:
                    curr_line.append(word)
                else:
                    lines.append(" ".join(curr_line))
                    curr_line = [word]
            if curr_line:
                lines.append(" ".join(curr_line))

        self._wrap_cache_key = cache_key
        self._wrap_cache_lines = lines
        return lines

    # ------------------------------------------------------------------
    # Input Processing
    # ------------------------------------------------------------------

    def process_event(
        self,
        event: pygame.event.Event,
        mouse_pos: Tuple[int, int] = (0, 0),
        surface: Optional[pygame.Surface] = None,
    ) -> bool:
        """Consumes input while open, returning True to block underlying world layers."""
        if not self.is_open:
            return False

        target_surf = surface if surface is not None else pygame.display.get_surface()
        surf_size = (
            target_surf.get_size()
            if target_surf is not None
            else self._last_surface_size
        )
        mx, my = self._resolve_screen_mouse(mouse_pos, surf_size, event=event)
        layout = self._get_layout(surf_size)
        left_rect = layout["left"]
        right_rect = layout["right"]

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
                return True
            if event.key == pygame.K_DOWN:
                if self.selected_work:
                    self.reader_scroll_offset += 24
                else:
                    self.scroll_offset += 60
                return True
            if event.key == pygame.K_UP:
                if self.selected_work:
                    self.reader_scroll_offset = max(0, self.reader_scroll_offset - 24)
                else:
                    self.scroll_offset = max(0, self.scroll_offset - 60)
                return True

        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                if layout["close_btn"].collidepoint(mx, my):
                    self.close()
                    return True

                if left_rect.collidepoint(mx, my):
                    works = self._fetch_published_works()
                    item_height = 60
                    for i, work in enumerate(works):
                        card_y = (i * item_height) - self.scroll_offset
                        card_screen_rect = pygame.Rect(
                            left_rect.x,
                            left_rect.y + card_y,
                            left_rect.width - 8,
                            item_height - 6,
                        )
                        if card_screen_rect.collidepoint(mx, my):
                            self.selected_work = work
                            self.reader_scroll_offset = 0
                            self._wrap_cache_key = None
                            return True

            elif event.button == 4:  # Legacy wheel up
                if right_rect.collidepoint(mx, my) and self.selected_work:
                    self.reader_scroll_offset = max(0, self.reader_scroll_offset - 24)
                else:
                    self.scroll_offset = max(0, self.scroll_offset - 34)
                return True

            elif event.button == 5:  # Legacy wheel down
                if right_rect.collidepoint(mx, my) and self.selected_work:
                    self.reader_scroll_offset += 24
                else:
                    self.scroll_offset += 34
                return True

        elif event.type == pygame.MOUSEWHEEL:
            if right_rect.collidepoint(mx, my) and self.selected_work:
                self.reader_scroll_offset = max(
                    0, self.reader_scroll_offset - (event.y * 24)
                )
            else:
                self.scroll_offset = max(0, self.scroll_offset - (event.y * 34))
            return True

        return True

    # ------------------------------------------------------------------
    # Rendering (FrameContext + Legacy Direct Render)
    # ------------------------------------------------------------------

    def draw(self, frame: FrameContext) -> None:
        """Single-pass FrameContext draw hook invoked by OverlayManager."""
        if not self.is_open:
            return

        target = getattr(frame, "target", None) or pygame.display.get_surface()
        if target is None:
            return

        self._last_surface_size = target.get_size()
        self._last_scale = float(getattr(frame, "scale", 1.0) or 1.0)
        raw_offset = getattr(frame, "offset", (0, 0)) or (0, 0)
        self._last_offset = (int(raw_offset[0]), int(raw_offset[1]))

        screen_mouse = getattr(frame, "screen_mouse_pos", None)
        if screen_mouse is None:
            raw_mouse = getattr(frame, "mouse_pos", pygame.mouse.get_pos())
            screen_mouse = self._resolve_screen_mouse(raw_mouse, self._last_surface_size)

        self.render(target, screen_mouse)

    def render(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        """Renders overlay frame container, dual pages, and catalog/reader content."""
        if not self.is_open:
            return

        surf_size = surface.get_size()
        self._last_surface_size = surf_size
        mx, my = self._resolve_screen_mouse(virtual_mouse_pos, surf_size)
        layout = self._get_layout(surf_size)
        bg_rect = layout["bg"]
        close_btn_rect = layout["close_btn"]

        # 1. Backdrop dim mask
        dim_mask = pygame.Surface(surf_size, pygame.SRCALPHA)
        dim_mask.fill((0, 0, 0, 140))
        surface.blit(dim_mask, (0, 0))

        # 2. Portfolio spread background (cached scaled sprite or procedural fallback)
        if self.bg_img_raw and not self.img_load_failed:
            if (
                self._scaled_bg_cache is None
                or self._scaled_bg_cache[0] != bg_rect.size
            ):
                scaled = pygame.transform.scale(self.bg_img_raw, bg_rect.size)
                self._scaled_bg_cache = (bg_rect.size, scaled)
            surface.blit(self._scaled_bg_cache[1], bg_rect.topleft)
        else:
            self._render_fallback_book(surface, bg_rect)

        # 3. Persistent Close Button
        close_hover = close_btn_rect.collidepoint(mx, my)
        close_bg = (190, 50, 50) if close_hover else (130, 40, 40)
        pygame.draw.rect(surface, close_bg, close_btn_rect, border_radius=4)
        pygame.draw.rect(
            surface, (230, 110, 110), close_btn_rect, width=1, border_radius=4
        )
        x_lbl = self.font_body.render("X", True, (255, 255, 255))
        xx = close_btn_rect.x + (close_btn_rect.width - x_lbl.get_width()) // 2
        xy = close_btn_rect.y + (close_btn_rect.height - x_lbl.get_height()) // 2
        surface.blit(x_lbl, (xx, xy))

        # 4. Left Catalog Page & Right Manuscript Reader Page
        self._render_catalog_view(surface, layout, (mx, my))
        self._render_reader_view(surface, layout)

    @staticmethod
    def _render_fallback_book(surface: pygame.Surface, bg_rect: pygame.Rect) -> None:
        """Draws a clean leather-and-parchment folio if portfolio.png is unavailable."""
        pygame.draw.rect(surface, (64, 42, 28), bg_rect, border_radius=10)
        pygame.draw.rect(surface, (140, 102, 66), bg_rect, width=3, border_radius=10)
        inner = bg_rect.inflate(-18, -18)
        pygame.draw.rect(surface, (238, 228, 206), inner, border_radius=6)
        spine_x = inner.centerx
        pygame.draw.line(
            surface,
            (185, 172, 148),
            (spine_x, inner.top + 8),
            (spine_x, inner.bottom - 8),
            2,
        )

    @staticmethod
    def _draw_native_scrollbar(
        surface: pygame.Surface,
        track_rect: pygame.Rect,
        visible_span: int,
        total_span: int,
        scroll_offset: int,
    ) -> None:
        """Draws a proportional screen-space scrollbar directly onto ``surface``."""
        if total_span <= visible_span or total_span <= 0 or track_rect.height <= 0:
            return

        track_surf = pygame.Surface(track_rect.size, pygame.SRCALPHA)
        pygame.draw.rect(
            track_surf,
            COLOR_SCROLL_TRACK,
            track_surf.get_rect(),
            border_radius=2,
        )
        surface.blit(track_surf, track_rect.topleft)

        max_scroll = max(1, total_span - visible_span)
        thumb_h = max(16, int(track_rect.height * (visible_span / total_span)))
        thumb_h = min(track_rect.height, thumb_h)
        scroll_pct = max(0.0, min(1.0, scroll_offset / max_scroll))
        thumb_y = track_rect.y + int((track_rect.height - thumb_h) * scroll_pct)

        pygame.draw.rect(
            surface,
            COLOR_SCROLL_THUMB,
            (track_rect.x, thumb_y, track_rect.width, thumb_h),
            border_radius=2,
        )

    def _render_catalog_view(
        self,
        surface: pygame.Surface,
        layout: Dict[str, pygame.Rect],
        mouse_pos: Tuple[int, int],
    ) -> None:
        """Renders the scrollable list of published works on the left folio page."""
        mx, my = mouse_pos
        list_rect = layout["left"]
        item_height = 60

        works = self._fetch_published_works()

        header_txt = self.font_body.render(
            f"Portfolio Collection (Total: {len(works)})", True, COLOR_INK_MUTED
        )
        surface.blit(header_txt, (list_rect.x, list_rect.y - 24))

        if not works:
            empty_txt = self.font_body.render(
                "(No works in portfolio)", True, COLOR_INK_FAINT
            )
            surface.blit(empty_txt, (list_rect.x + 12, list_rect.y + 12))
            return

        total_content_height = len(works) * item_height
        max_scroll = max(0, total_content_height - list_rect.height)
        self.scroll_offset = max(0, min(self.scroll_offset, max_scroll))

        clip_surf = pygame.Surface(list_rect.size, pygame.SRCALPHA)
        selected_id = self.selected_work["id"] if self.selected_work else None

        for i, parsed in enumerate(works):
            card_y = (i * item_height) - self.scroll_offset
            if card_y < -item_height or card_y > list_rect.height:
                continue

            card_rect = pygame.Rect(0, card_y, list_rect.width - 12, item_height - 6)
            card_screen_rect = pygame.Rect(
                list_rect.x,
                list_rect.y + card_y,
                card_rect.width,
                card_rect.height,
            )

            is_selected = selected_id is not None and parsed["id"] == selected_id
            is_hovered = card_screen_rect.collidepoint(mx, my)

            if is_selected:
                pygame.draw.rect(clip_surf, COLOR_CARD_SEL_FILL, card_rect, border_radius=4)
                pygame.draw.rect(
                    clip_surf, COLOR_CARD_SEL_BORDER, card_rect, width=2, border_radius=4
                )
            elif is_hovered:
                pygame.draw.rect(
                    clip_surf, COLOR_CARD_HOVER_FILL, card_rect, border_radius=4
                )
                pygame.draw.rect(
                    clip_surf,
                    COLOR_CARD_HOVER_BORDER,
                    card_rect,
                    width=1,
                    border_radius=4,
                )
            else:
                pygame.draw.rect(
                    clip_surf,
                    COLOR_CARD_IDLE_BORDER,
                    card_rect,
                    width=1,
                    border_radius=4,
                )

            # Publisher Initial Monogram Badge
            icon_rect = pygame.Rect(card_rect.x + 6, card_rect.y + 6, 40, 40)
            pygame.draw.rect(clip_surf, COLOR_BADGE_BG, icon_rect, border_radius=4)
            pygame.draw.rect(
                clip_surf, COLOR_BADGE_BORDER, icon_rect, width=1, border_radius=4
            )

            initial = str(parsed["publisher"] or "P")[0].upper()
            icon_txt = self.font_icon.render(initial, True, COLOR_BADGE_TEXT)
            ix = icon_rect.x + (icon_rect.width - icon_txt.get_width()) // 2
            iy = icon_rect.y + (icon_rect.height - icon_txt.get_height()) // 2
            clip_surf.blit(icon_txt, (ix, iy))

            # Title & Metadata
            raw_title = str(parsed["title"]).replace(".txt", "").replace("_", " ")
            clean_title = fit_text(
                raw_title, self.font_title, max(24, card_rect.width - 96), ellipsis=True
            )
            title_txt = self.font_title.render(clean_title, True, COLOR_INK_DARK)
            clip_surf.blit(title_txt, (card_rect.x + 54, card_rect.y + 6))

            genre_disp = (
                f"{parsed['genre']} ({parsed['subgenre']})"
                if parsed["subgenre"]
                else str(parsed["genre"])
            )
            details_str = fit_text(
                f"{parsed['publisher']} | {genre_disp}",
                self.font_small,
                max(24, card_rect.width - 115),
                ellipsis=True,
            )
            details_txt = self.font_small.render(details_str, True, COLOR_INK_MUTED)
            clip_surf.blit(details_txt, (card_rect.x + 54, card_rect.y + 25))

            # Rank Badge & Coin Payout
            rank_letter, rank_color = self._get_rank(parsed["score"])
            rank_txt = self.font_header.render(f"[{rank_letter}]", True, rank_color)
            clip_surf.blit(
                rank_txt, (card_rect.right - rank_txt.get_width() - 6, card_rect.y + 5)
            )

            stats_txt = self.font_body.render(
                f"+${parsed['payout']}", True, COLOR_PAYOUT
            )
            clip_surf.blit(
                stats_txt,
                (card_rect.right - stats_txt.get_width() - 8, card_rect.y + 27),
            )

        surface.blit(clip_surf, list_rect.topleft)

        if total_content_height > list_rect.height:
            track_rect = pygame.Rect(
                list_rect.right - 4, list_rect.y, 4, list_rect.height
            )
            self._draw_native_scrollbar(
                surface,
                track_rect,
                list_rect.height,
                total_content_height,
                self.scroll_offset,
            )

    def _render_reader_view(
        self,
        surface: pygame.Surface,
        layout: Dict[str, pygame.Rect],
    ) -> None:
        """Renders the selected manuscript text on the right folio page."""
        parsed = self.selected_work
        reader_rect = layout["right"]

        if not parsed:
            placeholder = self.font_body.render(
                "Select a piece to view details...", True, COLOR_INK_FAINT
            )
            surface.blit(placeholder, (reader_rect.x + 12, reader_rect.y + 12))
            return

        raw_title = str(parsed["title"]).replace(".txt", "").replace("_", " ")
        clean_title = fit_text(
            raw_title, self.font_header, max(40, reader_rect.width - 12), ellipsis=True
        )
        title_surf = self.font_header.render(clean_title, True, COLOR_INK_DARK)
        surface.blit(title_surf, (reader_rect.x, reader_rect.y))

        rank_letter, _ = self._get_rank(parsed["score"])
        word_count = parsed.get("word_count", 0)
        wc_segment = f" | {word_count} words" if word_count else ""
        sub_info = (
            f"{parsed['publisher']} | {parsed['genre']} | "
            f"Grade: [{rank_letter}]{wc_segment}"
        )
        sub_surf = self.font_small.render(
            fit_text(
                sub_info, self.font_small, max(40, reader_rect.width - 12), ellipsis=True
            ),
            True,
            COLOR_INK_MUTED,
        )
        surface.blit(sub_surf, (reader_rect.x, reader_rect.y + 24))

        pygame.draw.line(
            surface,
            COLOR_RULE,
            (reader_rect.x, reader_rect.y + 42),
            (reader_rect.right - 12, reader_rect.y + 42),
        )

        text_rect = pygame.Rect(
            reader_rect.x,
            reader_rect.y + 50,
            reader_rect.width,
            reader_rect.height - 50,
        )
        line_height = 20
        wrapped_lines = self._get_wrapped_manuscript(
            parsed, max(40, text_rect.width - 20)
        )
        total_text_h = len(wrapped_lines) * line_height

        max_scroll = max(0, total_text_h - text_rect.height)
        self.reader_scroll_offset = max(0, min(self.reader_scroll_offset, max_scroll))

        reader_surf = pygame.Surface(text_rect.size, pygame.SRCALPHA)
        for i, line_str in enumerate(wrapped_lines):
            line_y = (i * line_height) - self.reader_scroll_offset
            if -line_height <= line_y <= text_rect.height and line_str:
                line_surf = self.font_text.render(line_str, True, COLOR_INK_BODY)
                reader_surf.blit(line_surf, (0, line_y))

        surface.blit(reader_surf, text_rect.topleft)

        if total_text_h > text_rect.height:
            track_rect = pygame.Rect(
                text_rect.right - 4, text_rect.y, 4, text_rect.height
            )
            self._draw_native_scrollbar(
                surface,
                track_rect,
                text_rect.height,
                total_text_h,
                self.reader_scroll_offset,
            )