"""Community Progress UI view (3.Community tab) for project funding and milestones."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple, Union

import pygame

from domain.persistence import PlayerLevelUp, SaveSlotReset
from domain.projects import CommunityProject, ProjectCatalog
from game.terminal.views.achievements.card_renderer import (
    CommunityPalette,
    DEFAULT_COMMUNITY_PALETTE,
    render_project_card,
    render_project_tooltip,
)
from game.terminal.views.achievements.catalog_sync import (
    ProjectDisplayData,
    ProjectProgressTracker,
)
from ui_core.base_view import BaseView
from ui_core.frame_context import ColorRGB, FrameContext
from ui_core.scroll_list import draw_scrollbar

__all__ = ["AchievementsView", "CRT_GLASS_RECT"]

#: Inner CRT glass viewport bounds on the 320x180 virtual canvas.
CRT_GLASS_RECT: pygame.Rect = pygame.Rect(40, 20, 240, 128)


class AchievementsView(BaseView):
    """Community Progress UI module (3.Community tab) displaying community project
    funding progress, acceptance/lock states, completed milestones, and hover popups.
    """

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        json_path: str = "data/community_projects.json",
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        super().__init__(event_bus)
        self.save_manager = save_manager
        self.json_path = json_path

        # 320x180 CRT Paper Layout (right of red margin line x=44, above bottom toolbar y=144)
        self.scroll_offset: int = 0
        self.start_x: int = 48
        self.start_y: int = 46
        self.row_height: int = 24
        self.max_visible_rows: int = 4
        self.card_width: int = 234
        self.card_height: int = 21

        # Inner CRT glass bounds on 320x180 canvas (clamps hover tooltips inside bezel)
        self.screen_bounds: pygame.Rect = CRT_GLASS_RECT.copy()

        # Notebook ink palette
        self.color_title: ColorRGB = DEFAULT_COMMUNITY_PALETTE.title
        self.color_desc: ColorRGB = DEFAULT_COMMUNITY_PALETTE.desc
        self.color_unlocked: ColorRGB = DEFAULT_COMMUNITY_PALETTE.unlocked
        self.color_locked: ColorRGB = DEFAULT_COMMUNITY_PALETTE.locked

        # Domain catalog & dirty-flagged progress tracker
        self._tracker = ProjectProgressTracker(
            save_manager=save_manager,
            json_path=json_path,
            project_catalog=project_catalog,
        )
        self._tracker.load_projects()
        self._register_event_subscriptions()

    # ==========================================================================
    # COMPATIBILITY PROPERTIES (BACKWARD-COMPATIBLE STATE ACCESSORS)
    # ==========================================================================

    @property
    def project_catalog(self) -> ProjectCatalog:
        return self._tracker.project_catalog

    @project_catalog.setter
    def project_catalog(self, value: ProjectCatalog) -> None:
        self._tracker.project_catalog = value

    @property
    def projects(self) -> List[CommunityProject]:
        return self._tracker.projects

    @projects.setter
    def projects(self, value: List[CommunityProject]) -> None:
        self._tracker.projects = value

    @property
    def all_achievements(self) -> List[Dict[str, Any]]:
        return self._tracker.all_achievements

    @all_achievements.setter
    def all_achievements(self, value: List[Dict[str, Any]]) -> None:
        self._tracker.all_achievements = value

    @property
    def completed_project_ids(self) -> Set[str]:
        return self._tracker.completed_project_ids

    @property
    def accepted_project_ids(self) -> Set[str]:
        return self._tracker.accepted_project_ids

    @property
    def project_investments(self) -> Dict[str, int]:
        return self._tracker.project_investments

    @property
    def project_states(self) -> Dict[str, Tuple[str, str]]:
        return self._tracker.project_states

    # ==========================================================================
    # EVENT SUBSCRIPTIONS & SAVE MANAGER SYNC
    # ==========================================================================

    def _register_event_subscriptions(self) -> None:
        """Subscribes to progression and funding events to invalidate cached state."""
        for event_key in (
            "PROJECT_ACCEPTED",
            "PROJECT_INVESTED",
            "PROJECT_COMPLETED",
            "COMMUNITY_PROJECT_COMPLETED",
            "SUBMISSION_APPROVED",
            "PLAYER_LEVEL_UP",
            "DEBUG_CLEAR_PORTFOLIO",
            "SAVE_SLOT_RESET",
            PlayerLevelUp,
            SaveSlotReset,
        ):
            self.subscribe(event_key, self._mark_dirty)

    def _mark_dirty(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Marks cached project progress stale so the next draw pass refreshes once."""
        self._tracker.mark_dirty()

    def set_save_manager(
        self,
        save_manager: Optional[Any],
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Updates the active ``SaveManager`` (e.g., on save slot load) and refreshes state."""
        self.save_manager = save_manager
        self._tracker.save_manager = save_manager
        if project_catalog is not None:
            self._tracker.project_catalog = project_catalog
        else:
            self._tracker.project_catalog.save_manager = save_manager

        self._tracker.mark_dirty()
        self._tracker.refresh()

    # ==========================================================================
    # INPUT HANDLING
    # ==========================================================================

    def process_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> bool:
        """Handles mouse-wheel, keyboard arrow, and scrollbar track navigation."""
        total_items = (
            len(self.projects) if self.projects else len(self.all_achievements)
        )
        max_scroll = max(0, total_items - self.max_visible_rows)
        if max_scroll <= 0:
            return False

        if event.type == pygame.MOUSEWHEEL:
            self.scroll_offset = max(
                0, min(self.scroll_offset - event.y, max_scroll)
            )
            return True

        if event.type == pygame.KEYDOWN:
            if event.key == pygame.K_UP:
                self.scroll_offset = max(0, self.scroll_offset - 1)
                return True
            if event.key == pygame.K_DOWN:
                self.scroll_offset = min(max_scroll, self.scroll_offset + 1)
                return True

        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = virtual_mouse_pos
            track_rect = pygame.Rect(
                self.start_x + self.card_width + 2,
                self.start_y,
                6,
                (self.max_visible_rows * self.row_height) - 3,
            )
            if track_rect.collidepoint((mx, my)):
                ratio = (my - track_rect.top) / max(1, track_rect.height)
                self.scroll_offset = max(
                    0, min(int(round(ratio * max_scroll)), max_scroll)
                )
                return True

        return False

    # ==========================================================================
    # SINGLE-PASS FRAMECONTEXT RENDERING
    # ==========================================================================

    def draw(self, frame: FrameContext) -> None:
        """Renders project cards, progress bars, scrollbar, and hover tooltip."""
        self._tracker.save_manager = self.save_manager
        if self._tracker.needs_refresh(self.save_manager):
            self._tracker.refresh()

        palette = CommunityPalette(
            title=self.color_title,
            desc=self.color_desc,
            unlocked=self.color_unlocked,
            locked=self.color_locked,
        )
        hovered_project: Optional[ProjectDisplayData] = None

        items_source: List[Union[CommunityProject, Dict[str, Any]]] = (
            list(self.projects) if self.projects else list(self.all_achievements)
        )
        total_items = len(items_source)
        max_scroll = max(0, total_items - self.max_visible_rows)
        self.scroll_offset = max(0, min(self.scroll_offset, max_scroll))
        visible_items = items_source[
            self.scroll_offset : self.scroll_offset + self.max_visible_rows
        ]

        for idx, entry in enumerate(visible_items):
            info = self._tracker.build_display_data(entry)
            vy = self.start_y + (idx * self.row_height)
            v_card_rect = pygame.Rect(
                self.start_x, vy, self.card_width, self.card_height
            )
            is_hovered = v_card_rect.collidepoint(frame.mouse_pos)
            if is_hovered:
                hovered_project = info

            render_project_card(
                frame=frame,
                v_card_rect=v_card_rect,
                info=info,
                is_hovered=is_hovered,
                palette=palette,
            )

        # Proportional scrollbar when projects exceed visible capacity
        v_track_rect = pygame.Rect(
            self.start_x + self.card_width + 3,
            self.start_y,
            3,
            (self.max_visible_rows * self.row_height) - 3,
        )
        draw_scrollbar(
            frame,
            v_track_rect,
            visible_span=self.max_visible_rows,
            total_span=total_items,
            scroll_offset=self.scroll_offset,
            track_color=(210, 215, 210),
            thumb_color=(120, 160, 120),
        )

        # Render hover detail popup above cards when hovering an entry
        if hovered_project is not None:
            render_project_tooltip(
                frame=frame,
                info=hovered_project,
                screen_bounds=self.screen_bounds,
                palette=palette,
            )

    # ==========================================================================
    # LEGACY DUAL-PASS COMPATIBILITY SHIMS
    # ==========================================================================

    def render(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        **kwargs: Any,
    ) -> None:
        """Legacy Pass 1 fallback render when invoked standalone without FrameContext."""
        self.draw(FrameContext.for_fallback(surface, virtual_mouse_pos))

    def render_high_res(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
    ) -> None:
        """Legacy Pass 2 high-res projection shim."""
        self.draw(
            FrameContext.for_screen(
                surface,
                virtual_mouse_pos=virtual_mouse_pos,
                scale=scale,
                offset=offset,
            )
        )