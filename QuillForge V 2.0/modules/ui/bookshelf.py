import pygame
import os
from typing import Optional, Dict, Any, Tuple, List


class BookshelfView:
    """High-resolution interactive Bookshelf overlay and manuscript reader view.
    
    Renders directly on top of the screen display utilizing a scalable pixel-art 
    portfolio background. Maintains crisp 1:1 text legibility across two pages.
    """

    def __init__(self, event_bus: Optional[Any] = None, save_manager: Optional[Any] = None):
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.is_open: bool = False

        self.scroll_offset = 0
        self.selected_work: Optional[Tuple] = None
        self.reader_scroll_offset = 0

        # Background Asset Management
        self.bg_img_raw: Optional[pygame.Surface] = None
        self.img_load_failed: bool = False
        self.bg_aspect: float = 16 / 9

        pygame.font.init()
        # High-legibility font suite (Darkened for light parchment visibility)
        self.font_header = pygame.font.SysFont("Trebuchet MS", 18, bold=True)
        self.font_title = pygame.font.SysFont("Trebuchet MS", 15, bold=True)
        self.font_body = pygame.font.SysFont("Segoe UI", 13, bold=True)
        self.font_small = pygame.font.SysFont("Segoe UI", 12)
        self.font_text = pygame.font.SysFont("Georgia", 14)
        self.font_icon = pygame.font.SysFont("Trebuchet MS", 18, bold=True)

        if self.event_bus and hasattr(self.event_bus, "subscribe"):
            self.event_bus.subscribe("OPEN_ARCHIVE", self._on_open_archive)
            self.event_bus.subscribe("OPEN_BOOKSHELF", self._on_open_archive)
            self.event_bus.subscribe("CLOSE_BOOKSHELF", self._on_close)

    def _on_open_archive(self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any) -> None:
        self.open()

    def _on_close(self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any) -> None:
        self.close()

    def open(self) -> None:
        self.is_open = True
        self.scroll_offset = 0
        self.selected_work = None
        self.reader_scroll_offset = 0
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("BOOKSHELF_OPENED")

    def close(self) -> None:
        self.is_open = False
        self.selected_work = None
        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit("BOOKSHELF_CLOSED")

    def reset_scroll(self) -> None:
        self.scroll_offset = 0
        self.reader_scroll_offset = 0

    def _load_background(self) -> None:
        """Lazily loads the background image to ensure Pygame display context exists."""
        if self.bg_img_raw is None and not self.img_load_failed:
            try:
                path = os.path.join("assets", "ui", "overlays", "portfolio.png")
                self.bg_img_raw = pygame.image.load(path).convert_alpha()
                self.bg_aspect = self.bg_img_raw.get_width() / self.bg_img_raw.get_height()
            except Exception as e:
                print(f"Warning: Failed to load bookshelf UI background: {e}")
                self.img_load_failed = True

    def _get_layout(self, surface: pygame.Surface) -> Dict[str, pygame.Rect]:
        """Calculates dynamic screen layout rects based on the portfolio asset's aspect ratio."""
        self._load_background()
        
        sw, sh = surface.get_size()
        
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
            int(scaled_h * 0.68)
        )
        
        right_page_rect = pygame.Rect(
            bx + int(scaled_w * 0.52),
            by + int(scaled_h * 0.12),
            int(scaled_w * 0.42),
            int(scaled_h * 0.78)
        )

        close_btn_rect = pygame.Rect(bg_rect.right - 36, bg_rect.y + 12, 32, 28)

        return {
            "bg": bg_rect,
            "left": left_page_rect,
            "right": right_page_rect,
            "close_btn": close_btn_rect,
        }

    def _parse_work_tuple(self, work: Tuple, index: int) -> Dict[str, Any]:
        """Safely extracts work data regardless of the underlying DB schema length."""
        data = {
            "id": str(index),
            "title": "Untitled Work",
            "publisher": "Unknown",
            "genre": "General",
            "subgenre": "",
            "content": "(Empty Manuscript)",
            "payout": 0,
            "score": "C",
            "word_count": 0,
            "pub_date": "Unknown"
        }
        if not work:
            return data

        # Newer comprehensive 11-column schema
        if len(work) >= 11:
            data["id"] = work[0]
            data["title"] = work[2] or work[1] or "Untitled Work"
            data["publisher"] = work[3]
            data["genre"] = work[4]
            data["subgenre"] = work[5]
            data["content"] = work[6]
            data["payout"] = work[7]
            data["score"] = work[8]
            data["word_count"] = work[9]
            data["pub_date"] = work[10]
        # Legacy 6-column schema: (title, publisher, genre, content, payout, published_at)
        elif len(work) == 6:
            data["title"] = work[0] or "Untitled Work"
            data["publisher"] = work[1]
            data["genre"] = work[2]
            data["content"] = work[3]
            data["payout"] = work[4]
            data["pub_date"] = work[5]
        # Fallback for unexpected lengths
        elif len(work) > 0:
            data["title"] = str(work[0])
            if len(work) >= 5:
                data["publisher"] = work[1]
                data["genre"] = work[2]
                data["content"] = work[3]
                data["payout"] = work[4]
        
        return data

    def _get_rank(self, score: Any) -> Tuple[str, Tuple[int, int, int]]:
        """Calculates letter grade rank and badge color."""
        if isinstance(score, str):
            score_str = score.upper().strip()
            if score_str in ("S", "A", "B", "C", "D"):
                if score_str == "S":
                    return "S", (200, 150, 20)
                elif score_str == "A":
                    return "A", (30, 150, 50)
                elif score_str == "B":
                    return "B", (40, 100, 180)
                elif score_str == "C":
                    return "C", (180, 100, 30)
                return "D", (180, 40, 40)

        try:
            val = float(score)
            if 0 < val <= 1.0:
                val *= 100.0
            val = int(val)
        except (ValueError, TypeError):
            val = 0

        if val >= 90:
            return "S", (200, 150, 20)
        elif val >= 80:
            return "A", (30, 150, 50)
        elif val >= 70:
            return "B", (40, 100, 180)
        elif val >= 60:
            return "C", (180, 100, 30)
        return "D", (180, 40, 40)

    def _wrap_text(self, text: str, font: pygame.font.Font, max_width: int) -> List[str]:
        """Wraps manuscript text cleanly to fit inside reader view."""
        lines = []
        for line in text.split("\n"):
            if not line:
                lines.append("")
                continue
            words = line.split(" ")
            curr_line: List[str] = []
            for w in words:
                test_line = " ".join(curr_line + [w])
                if font.size(test_line)[0] <= max_width or not curr_line:
                    curr_line.append(w)
                else:
                    lines.append(" ".join(curr_line))
                    curr_line = [w]
            if curr_line:
                lines.append(" ".join(curr_line))
        return lines

    def process_event(self, event: pygame.event.Event, mouse_pos: Tuple[int, int] = (0, 0), surface: Optional[pygame.Surface] = None) -> bool:
        """Processes input when open, returning True to block lower world input layers."""
        if not self.is_open:
            return False

        mx, my = mouse_pos
        target_surf = surface if surface is not None else pygame.display.get_surface()
        layout = self._get_layout(target_surf)
        left_rect = layout["left"]
        right_rect = layout["right"]

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                self.close()
                return True

        elif event.type == pygame.MOUSEBUTTONDOWN:
            if event.button == 1:
                if layout["close_btn"].collidepoint(mx, my):
                    self.close()
                    return True

                if left_rect.collidepoint(mx, my):
                    works: List[Tuple] = []
                    if self.save_manager and hasattr(self.save_manager, "get_published_works"):
                        works = self.save_manager.get_published_works()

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
                            return True

            # Dual-pane scrolling
            elif event.button == 4:  # Scroll Up
                if right_rect.collidepoint(mx, my) and self.selected_work:
                    self.reader_scroll_offset = max(0, self.reader_scroll_offset - 24)
                else:
                    self.scroll_offset = max(0, self.scroll_offset - 34)
                return True
            elif event.button == 5:  # Scroll Down
                if right_rect.collidepoint(mx, my) and self.selected_work:
                    self.reader_scroll_offset += 24
                else:
                    self.scroll_offset += 34
                return True

        elif event.type == pygame.MOUSEWHEEL:
            if right_rect.collidepoint(mx, my) and self.selected_work:
                self.reader_scroll_offset = max(0, self.reader_scroll_offset - (event.y * 24))
            else:
                self.scroll_offset = max(0, self.scroll_offset - (event.y * 34))
            return True

        return True

    def render(self, surface: pygame.Surface, virtual_mouse_pos: Tuple[int, int] = (0, 0)) -> None:
        """Renders overlay frame container, dual pages, and view content."""
        if not self.is_open:
            return

        mx, my = virtual_mouse_pos
        layout = self._get_layout(surface)
        bg_rect = layout["bg"]
        close_btn_rect = layout["close_btn"]

        dim_mask = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        dim_mask.fill((0, 0, 0, 140))
        surface.blit(dim_mask, (0, 0))

        if self.bg_img_raw and not self.img_load_failed:
            scaled_bg = pygame.transform.scale(self.bg_img_raw, bg_rect.size)
            surface.blit(scaled_bg, bg_rect.topleft)

        close_hover = close_btn_rect.collidepoint(mx, my)
        close_bg = (190, 50, 50) if close_hover else (130, 40, 40)
        pygame.draw.rect(surface, close_bg, close_btn_rect, border_radius=4)
        pygame.draw.rect(surface, (230, 110, 110), close_btn_rect, width=1, border_radius=4)
        x_lbl = self.font_body.render("X", True, (255, 255, 255))
        xx = close_btn_rect.x + (close_btn_rect.width - x_lbl.get_width()) // 2
        xy = close_btn_rect.y + (close_btn_rect.height - x_lbl.get_height()) // 2
        surface.blit(x_lbl, (xx, xy))

        self._render_catalog_view(surface, layout, virtual_mouse_pos)
        self._render_reader_view(surface, layout, virtual_mouse_pos)

    def _render_catalog_view(self, surface: pygame.Surface, layout: Dict[str, pygame.Rect], virtual_mouse_pos: Tuple[int, int]) -> None:
        """Renders the scrollable list of pieces on the left page."""
        mx, my = virtual_mouse_pos
        list_rect = layout["left"]
        item_height = 60

        works: List[Tuple] = []
        if self.save_manager and hasattr(self.save_manager, "get_published_works"):
            works = self.save_manager.get_published_works()

        # Database record diagnostics header
        diag_txt = self.font_body.render(f"Portfolio Collection (Total: {len(works)})", True, (120, 110, 100))
        surface.blit(diag_txt, (list_rect.x, list_rect.y - 24))

        if not works:
            empty_txt = self.font_body.render("(No works in portfolio)", True, (120, 110, 100))
            surface.blit(empty_txt, (list_rect.x + 12, list_rect.y + 12))
            return

        total_content_height = len(works) * item_height
        max_scroll = max(0, total_content_height - list_rect.height)
        self.scroll_offset = max(0, min(self.scroll_offset, max_scroll))

        clip_surf = pygame.Surface(list_rect.size, pygame.SRCALPHA)

        for i, work in enumerate(works):
            parsed = self._parse_work_tuple(work, i)
            card_y = (i * item_height) - self.scroll_offset

            if -item_height <= card_y <= list_rect.height:
                card_rect = pygame.Rect(0, card_y, list_rect.width - 12, item_height - 6)
                card_screen_rect = pygame.Rect(list_rect.x, list_rect.y + card_y, card_rect.width, card_rect.height)
                
                is_selected = (self.selected_work and self._parse_work_tuple(self.selected_work, 0)["id"] == parsed["id"])
                is_hovered = card_screen_rect.collidepoint(mx, my)

                if is_selected:
                    pygame.draw.rect(clip_surf, (210, 200, 180, 90), card_rect, border_radius=4)
                    pygame.draw.rect(clip_surf, (150, 130, 100, 200), card_rect, width=2, border_radius=4)
                elif is_hovered:
                    pygame.draw.rect(clip_surf, (220, 210, 190, 60), card_rect, border_radius=4)
                    pygame.draw.rect(clip_surf, (180, 160, 130, 180), card_rect, width=1, border_radius=4)
                else:
                    pygame.draw.rect(clip_surf, (180, 160, 130, 40), card_rect, width=1, border_radius=4)

                icon_rect = pygame.Rect(card_rect.x + 6, card_rect.y + 6, 40, 40)
                pygame.draw.rect(clip_surf, (30, 22, 18, 200), icon_rect, border_radius=4)
                pygame.draw.rect(clip_surf, (160, 120, 80, 200), icon_rect, width=1, border_radius=4)

                initial = str(parsed["publisher"] or "P")[0].upper()
                icon_txt = self.font_icon.render(initial, True, (240, 210, 160))
                ix = icon_rect.x + (icon_rect.width - icon_txt.get_width()) // 2
                iy = icon_rect.y + (icon_rect.height - icon_txt.get_height()) // 2
                clip_surf.blit(icon_txt, (ix, iy))

                clean_title = parsed["title"].replace(".txt", "").replace("_", " ")
                while self.font_title.size(clean_title)[0] > (card_rect.width - 90) and len(clean_title) > 3:
                    clean_title = clean_title[:-1]

                title_txt = self.font_title.render(clean_title, True, (40, 35, 30))
                clip_surf.blit(title_txt, (card_rect.x + 54, card_rect.y + 6))

                genre_disp = f"{parsed['genre']} ({parsed['subgenre']})" if parsed['subgenre'] else parsed['genre']
                details_str = f"{parsed['publisher']} | {genre_disp}"
                details_txt = self.font_small.render(details_str, True, (80, 75, 70))
                clip_surf.blit(details_txt, (card_rect.x + 54, card_rect.y + 24))

                rank_letter, rank_color = self._get_rank(parsed["score"])
                rank_txt = self.font_header.render(f"[{rank_letter}]", True, rank_color)
                clip_surf.blit(rank_txt, (card_rect.right - 30, card_rect.y + 6))

                stats_str = f"+${parsed['payout']}"
                stats_txt = self.font_body.render(stats_str, True, (40, 120, 40))
                clip_surf.blit(stats_txt, (card_rect.right - stats_txt.get_width() - 8, card_rect.y + 26))

        surface.blit(clip_surf, list_rect.topleft)

        if total_content_height > list_rect.height:
            track_x = list_rect.right - 4
            track_y = list_rect.y
            track_h = list_rect.height
            track_w = 4

            pygame.draw.rect(surface, (200, 190, 170, 100), (track_x, track_y, track_w, track_h), border_radius=2)
            thumb_h = max(16, int(track_h * (list_rect.height / total_content_height)))
            scroll_pct = self.scroll_offset / max_scroll if max_scroll > 0 else 0
            thumb_y = track_y + int((track_h - thumb_h) * scroll_pct)
            pygame.draw.rect(surface, (140, 120, 100), (track_x, thumb_y, track_w, thumb_h), border_radius=2)

    def _render_reader_view(self, surface: pygame.Surface, layout: Dict[str, pygame.Rect], virtual_mouse_pos: Tuple[int, int]) -> None:
        """Renders manuscript text on the right page when a work is selected."""
        work = self.selected_work
        reader_rect = layout["right"]

        if not work:
            placeholder = self.font_body.render("Select a piece to view details...", True, (140, 130, 120))
            surface.blit(placeholder, (reader_rect.x + 12, reader_rect.y + 12))
            return

        parsed = self._parse_work_tuple(work, 0)
        clean_title = parsed["title"].replace(".txt", "").replace("_", " ")
        title_surf = self.font_header.render(clean_title, True, (40, 30, 20))
        surface.blit(title_surf, (reader_rect.x, reader_rect.y))

        rank_letter, rank_color = self._get_rank(parsed["score"])
        sub_info = f"{parsed['publisher']} | {parsed['genre']} | Grade: [{rank_letter}]"
        sub_surf = self.font_small.render(sub_info, True, (80, 70, 60))
        surface.blit(sub_surf, (reader_rect.x, reader_rect.y + 24))

        pygame.draw.line(surface, (180, 170, 150), (reader_rect.x, reader_rect.y + 42), (reader_rect.right - 12, reader_rect.y + 42))

        text_rect = pygame.Rect(reader_rect.x, reader_rect.y + 50, reader_rect.width, reader_rect.height - 50)
        line_height = 20
        wrapped_lines = self._wrap_text(str(parsed["content"]), self.font_text, text_rect.width - 20)
        total_text_h = len(wrapped_lines) * line_height

        max_scroll = max(0, total_text_h - text_rect.height)
        self.reader_scroll_offset = max(0, min(self.reader_scroll_offset, max_scroll))

        reader_surf = pygame.Surface(text_rect.size, pygame.SRCALPHA)

        for i, line_str in enumerate(wrapped_lines):
            line_y = (i * line_height) - self.reader_scroll_offset
            if -line_height <= line_y <= text_rect.height:
                line_surf = self.font_text.render(line_str, True, (50, 45, 40))
                reader_surf.blit(line_surf, (0, line_y))

        surface.blit(reader_surf, text_rect.topleft)

        if total_text_h > text_rect.height:
            track_x = text_rect.right - 4
            track_y = text_rect.y
            track_h = text_rect.height
            track_w = 4

            pygame.draw.rect(surface, (200, 190, 170, 100), (track_x, track_y, track_w, track_h), border_radius=2)
            thumb_h = max(16, int(track_h * (text_rect.height / total_text_h)))
            scroll_pct = self.reader_scroll_offset / max_scroll if max_scroll > 0 else 0
            thumb_y = track_y + int((track_h - thumb_h) * scroll_pct)
            pygame.draw.rect(surface, (140, 120, 100), (track_x, thumb_y, track_w, thumb_h), border_radius=2)