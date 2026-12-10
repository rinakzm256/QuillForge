"""Community Progress UI view (3.Community tab) for project funding and milestones.

Single Responsibility:
    Synchronizes community project definitions, acceptance states, prerequisite
    locks, and player investment totals via ``ProjectCatalog``, handles list
    scrolling (mouse wheel, keyboard arrows, and scrollbar track clicks), and
    renders scrollable project cards, progress bars, and hover detail popups.

Architecture & Coupling:
    - Hosted inside ``TerminalOS`` as the ``3.Community`` tab view.
    - Delegates project hydration, progression gates, and ``SaveManager`` state
      queries to ``ProjectCatalog`` and ``CommunityProject`` (``modules.projects``).
    - Inherits ``BaseTerminalView`` to share dual-pass rendering (``render_high_res``
      and ``render``) via a unified ``_draw()`` pipeline powered by ``RenderContext``.
    - EventBus Subscriptions:
        * ``PROJECT_ACCEPTED`` -> marks cached project state dirty for refresh.
        * ``PROJECT_INVESTED`` -> marks cached project state dirty for refresh.
        * ``PROJECT_COMPLETED`` -> marks cached project state dirty for refresh.
        * ``COMMUNITY_PROJECT_COMPLETED`` -> marks cached project state dirty.
        * ``SUBMISSION_APPROVED`` -> marks cached project state dirty (published count).
        * ``PLAYER_LEVEL_UP`` -> marks cached project state dirty (level gates).
        * ``DEBUG_CLEAR_PORTFOLIO`` -> marks cached project state dirty.
    - EventBus Emissions: None.

Dependencies:
    - Standard library: ``os``, ``typing``
    - Third-party: ``pygame``
    - Local domain: ``CommunityProject``, ``ProjectCatalog`` (``modules.projects``)
    - Local core: ``BaseTerminalView``, ``CRT_GLASS_RECT``, ``ColorRGB``,
      ``RenderContext``, ``draw_scrollbar``, ``fit_text``, ``get_font_cache``,
      ``wrap_text``
"""

from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Set, Tuple, Union

import pygame

from modules.projects import CommunityProject, ProjectCatalog

from ..core import (
    CRT_GLASS_RECT,
    BaseTerminalView,
    ColorRGB,
    RenderContext,
    draw_scrollbar,
    fit_text,
    get_font_cache,
    wrap_text,
)

__all__ = ["AchievementsView"]

# Canonical fallback definitions used only if data/community_projects.json is missing
_FALLBACK_PROJECTS: List[Dict[str, Any]] = [
    {
        "id": "proj_library",
        "tier": 1,
        "title": "Town Library Renovation",
        "desc": "Fund the restoration and expansion of the community book archive.",
        "goal": 500,
        "perk_name": "Archival Research Access",
        "perk_desc": "+15% Pay bonus on Cozy, Historical, and Mystery assignments.",
    },
    {
        "id": "proj_cafe",
        "tier": 1,
        "title": "Writers' Coffee House",
        "desc": "Establish a late-night hub with strong espresso for sci-fi & tech writers.",
        "goal": 750,
        "perk_name": "Late-Night Espresso Blend",
        "perk_desc": "+15% Pay bonus on Sci-Fi, Cyberpunk, and Tech assignments.",
    },
    {
        "id": "proj_newspaper",
        "tier": 1,
        "title": "Local Gazette Revival",
        "desc": "Save the town newspaper to give local writers regular syndication work.",
        "goal": 1000,
        "perk_name": "Town Syndicate Column",
        "perk_desc": "+$25 flat syndication royalty per approved submission.",
    },
    {
        "id": "proj_press",
        "tier": 2,
        "title": "Indie Co-op Printing Press",
        "desc": "Establish a local co-op press for independent zines and manuscripts.",
        "goal": 1800,
        "prereqs": ["proj_library", "proj_newspaper"],
        "min_level": 2,
        "perk_name": "Publisher Guild Accreditation",
        "perk_desc": "Unlocks Tier 3 & Tier 4 publishers on the Job Board.",
    },
    {
        "id": "proj_workshop",
        "tier": 2,
        "title": "Youth Writers Guild",
        "desc": "Sponsor writing workshops, critique circles, and supplies for young authors.",
        "goal": 2500,
        "prereqs": ["proj_library", "proj_cafe"],
        "min_level": 3,
        "perk_name": "Editorial Craft Mastery",
        "perk_desc": "+0.15x Multiplier to manuscript evaluation scores.",
    },
    {
        "id": "proj_sanctuary",
        "tier": 3,
        "title": "Mountain Writers' Sanctuary",
        "desc": "Build a quiet alpine retreat center for deep focus and long-form works.",
        "goal": 5000,
        "prereqs": ["proj_press", "proj_workshop"],
        "min_level": 4,
        "perk_name": "Alpine Retreat Fellowship",
        "perk_desc": "+20% Global pay bonus and +200 Max Words cap on all contracts.",
    },
]


class AchievementsView(BaseTerminalView):
    """Community Progress UI module (3.Community tab) displaying community project
    funding progress, acceptance/lock states, completed milestones, and hover popups.

    Supports high-resolution typography projection over the 320x180 pixel-art
    ``community_view.png`` canvas, ``ProjectCatalog`` synchronization with
    dirty-flag caching, and interactive list scrolling.

    Attributes:
        event_bus (Optional[Any]): Central pub/sub broker reference.
        save_manager (Optional[Any]): Persistence service queried for project
            acceptance, investment balances, and completion states.
        json_path (str): Relative path to the primary community projects JSON file.
        project_catalog (ProjectCatalog): Shared domain registry for loading and
            evaluating ``CommunityProject`` objects.
        projects (List[CommunityProject]): Ordered list of loaded project objects.
        scroll_offset (int): Index of the topmost visible project card in the list.
        start_x (int): Left X coordinate of project cards in 320x180 virtual space.
        start_y (int): Top Y coordinate of the first visible card in 320x180 space.
        row_height (int): Vertical pitch (card height + gap) per row in virtual pixels.
        max_visible_rows (int): Maximum number of project cards shown simultaneously.
        card_width (int): Width of each project card in 320x180 virtual pixels.
        card_height (int): Height of each project card in 320x180 virtual pixels.
        screen_bounds (pygame.Rect): Inner CRT glass viewport rectangle used to
            clamp hover tooltips so popups never bleed onto the monitor bezel.
        all_achievements (List[Dict[str, Any]]): Legacy-compatible raw project dicts.
        completed_project_ids (Set[str]): IDs of projects marked funded/completed.
        accepted_project_ids (Set[str]): IDs of projects explicitly accepted by the player.
        project_investments (Dict[str, int]): Maps project IDs to coins invested so far.
        project_states (Dict[str, Tuple[str, str]]): Maps project IDs to
            ``(status, lock_reason)`` tuples.
    """

    # ==========================================================================
    # INITIALIZATION & DATA LOADING
    # ==========================================================================

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        json_path: str = "data/community_projects.json",
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Initializes CRT layout geometry, project catalog, and EventBus listeners.

        Args:
            event_bus: Optional ``EventBus`` instance.
            save_manager: Optional ``SaveManager`` instance for reading project state.
            json_path: Relative path from project root to the project definitions JSON.
            project_catalog: Optional shared ``ProjectCatalog`` service instance.
        """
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
        self.color_title: ColorRGB = (20, 60, 25)
        self.color_desc: ColorRGB = (70, 80, 85)
        self.color_unlocked: ColorRGB = (46, 125, 50)
        self.color_locked: ColorRGB = (130, 130, 130)

        # Domain catalog & cached projection state
        self.project_catalog: ProjectCatalog = (
            project_catalog
            if project_catalog is not None
            else ProjectCatalog(
                save_manager=save_manager,
                json_path=self._resolve_json_path(),
            )
        )
        self.projects: List[CommunityProject] = []
        self.all_achievements: List[Dict[str, Any]] = []
        self.completed_project_ids: Set[str] = set()
        self.accepted_project_ids: Set[str] = set()
        self.project_investments: Dict[str, int] = {}
        self.project_states: Dict[str, Tuple[str, str]] = {}

        # Dirty-flag cache avoids querying SQLite on every frame at 60 FPS
        self._dirty: bool = True
        self._last_save_manager_id: int = id(save_manager)

        self._load_achievements()
        self._register_event_subscriptions()

    def _register_event_subscriptions(self) -> None:
        """Subscribes to progression and funding events to invalidate cached state."""
        for event_name in (
            "PROJECT_ACCEPTED",
            "PROJECT_INVESTED",
            "PROJECT_COMPLETED",
            "COMMUNITY_PROJECT_COMPLETED",
            "SUBMISSION_APPROVED",
            "PLAYER_LEVEL_UP",
            "DEBUG_CLEAR_PORTFOLIO",
        ):
            self.subscribe(event_name, self._mark_dirty)

    def _mark_dirty(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Marks cached project progress stale so the next render pass refreshes once."""
        self._dirty = True

    def set_save_manager(
        self,
        save_manager: Optional[Any],
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Updates the active ``SaveManager`` (e.g., on save slot load) and refreshes state.

        Args:
            save_manager: Active ``SaveManager`` instance or ``None``.
            project_catalog: Optional shared ``ProjectCatalog`` bound to ``save_manager``.
        """
        self.save_manager = save_manager
        if project_catalog is not None:
            self.project_catalog = project_catalog
        else:
            self.project_catalog.save_manager = save_manager

        self._dirty = True
        self._refresh_unlocked()

    def _resolve_project_root(self) -> str:
        """Locates the repository root directory containing ``data/``."""
        here = os.path.abspath(__file__)
        for levels_up in (4, 3):
            candidate = here
            for _ in range(levels_up):
                candidate = os.path.dirname(candidate)
            if os.path.isdir(os.path.join(candidate, "data")):
                return candidate
        return os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.dirname(here)))
        )

    def _resolve_json_path(self) -> str:
        """Resolves the first existing community projects JSON file path."""
        base_dir = self._resolve_project_root()
        candidates = [
            (
                self.json_path
                if os.path.isabs(self.json_path)
                else os.path.join(base_dir, self.json_path)
            ),
            os.path.join(base_dir, "data", "community_projects.json"),
            os.path.join(base_dir, "data", "achievements.json"),
        ]
        for path in candidates:
            if os.path.exists(path):
                return path
        return candidates[0]

    def _load_achievements(self) -> None:
        """Loads ``CommunityProject`` objects via ``ProjectCatalog`` or built-in defaults."""
        self.project_catalog.json_path = self._resolve_json_path()
        self.project_catalog.save_manager = self.save_manager
        self.project_catalog.reload()

        loaded_projects = self.project_catalog.all_projects()
        if not loaded_projects:
            loaded_projects = [
                CommunityProject.from_dict(entry) for entry in _FALLBACK_PROJECTS
            ]

        self.projects = loaded_projects
        self.all_achievements = [
            {
                "id": proj.id,
                "tier": proj.tier,
                "title": proj.title,
                "desc": proj.desc,
                "goal": proj.goal,
                "perk_name": proj.perk_name,
                "perk_desc": proj.perk_desc,
                "prereqs": list(proj.prereqs),
                "min_level": proj.min_level,
            }
            for proj in self.projects
        ]
        self._dirty = True

    def _refresh_unlocked(self) -> None:
        """Synchronizes acceptance, lock status, investment, and completion in one O(N) pass."""
        self.completed_project_ids.clear()
        self.accepted_project_ids.clear()
        self.project_investments.clear()
        self.project_states.clear()

        self.project_catalog.save_manager = self.save_manager

        if hasattr(self.project_catalog, "get_all_project_statuses"):
            snapshot = self.project_catalog.get_all_project_statuses()
            for proj in self.projects:
                if not proj.id:
                    continue
                invested, status, lock_reason = snapshot.get(
                    proj.id, (0, "AVAILABLE", "")
                )
                if invested >= proj.goal:
                    status = "COMPLETED"
                    lock_reason = ""

                self.project_investments[proj.id] = invested
                self.project_states[proj.id] = (status, lock_reason)

                if status == "COMPLETED":
                    self.completed_project_ids.add(proj.id)
                    self.accepted_project_ids.add(proj.id)
                elif status == "ACCEPTED":
                    self.accepted_project_ids.add(proj.id)
        else:
            # Compute shared progression prerequisites once outside the card loop
            completed_ids = self.project_catalog.get_completed_ids()
            player_level = self.project_catalog.get_player_level()
            published_count = self.project_catalog.get_published_count()
            title_lookup = self.project_catalog.title_lookup()

            for proj in self.projects:
                if not proj.id:
                    continue
                invested = self.project_catalog.get_invested_amount(proj.id)
                is_completed = (proj.id in completed_ids) or (invested >= proj.goal)
                is_accepted = is_completed or self.project_catalog.is_accepted(proj.id)
                status, lock_reason = proj.resolve_status(
                    is_accepted=is_accepted,
                    invested_amount=invested,
                    is_completed=is_completed,
                    completed_ids=completed_ids,
                    player_level=player_level,
                    published_count=published_count,
                    title_lookup=title_lookup,
                )

                self.project_investments[proj.id] = invested
                self.project_states[proj.id] = (status, lock_reason)

                if status == "COMPLETED":
                    self.completed_project_ids.add(proj.id)
                    self.accepted_project_ids.add(proj.id)
                elif status == "ACCEPTED":
                    self.accepted_project_ids.add(proj.id)

        self._dirty = False
        self._last_save_manager_id = id(self.save_manager)

    def _get_project_display_data(
        self, ach: Union[CommunityProject, Dict[str, Any]]
    ) -> Dict[str, Any]:
        """Normalizes lifecycle state and live investment data for a project card.

        Args:
            ach: A ``CommunityProject`` instance or legacy project dictionary.

        Returns:
            Dictionary containing ``id``, ``title``, ``desc``, ``perk_name``,
            ``perk``, ``tier``, ``goal``, ``invested``, ``status``,
            ``lock_reason``, ``is_completed``, ``is_accepted``, and ``is_locked``.
        """
        if isinstance(ach, CommunityProject):
            proj_id = ach.id
            title = ach.title
            desc = ach.desc
            perk_name = ach.perk_name
            perk = ach.perk_desc
            tier = ach.tier
            goal = max(1, ach.goal)
            invested = self.project_investments.get(proj_id, 0)
            status, lock_reason = self.project_states.get(proj_id, ("AVAILABLE", ""))
        else:
            proj_id = str(ach.get("id", ""))
            title = str(ach.get("title", ach.get("name", "Community Project")))
            desc = str(
                ach.get("desc", ach.get("description", "No description available."))
            )
            perk_name = str(ach.get("perk_name", ""))
            perk = str(ach.get("perk_desc", ach.get("perk", "")))
            tier = int(ach.get("tier", 1))
            goal = max(
                1, int(ach.get("goal", ach.get("target", ach.get("target_amount", 500))))
            )
            invested = self.project_investments.get(
                proj_id, int(ach.get("invested", 0))
            )
            if proj_id in self.project_states:
                status, lock_reason = self.project_states[proj_id]
            elif (
                ach.get("completed", False)
                or ach.get("unlocked", False)
                or (proj_id in self.completed_project_ids)
                or (invested >= goal)
            ):
                status, lock_reason = "COMPLETED", ""
            elif proj_id in self.accepted_project_ids or invested > 0:
                status, lock_reason = "ACCEPTED", ""
            else:
                status, lock_reason = "AVAILABLE", ""

        # Enforce consistent terminal status whenever invested balance meets or exceeds goal
        if invested >= goal:
            status = "COMPLETED"
            lock_reason = ""

        is_completed = status == "COMPLETED"
        is_accepted = status in ("ACCEPTED", "COMPLETED")
        is_locked = status == "LOCKED"

        return {
            "id": proj_id,
            "title": title,
            "desc": desc,
            "perk_name": perk_name,
            "perk": perk,
            "tier": tier,
            "goal": goal,
            "invested": invested,
            "status": status,
            "lock_reason": lock_reason,
            "is_completed": is_completed,
            "is_accepted": is_accepted,
            "is_locked": is_locked,
        }

    # ==========================================================================
    # INPUT HANDLING
    # ==========================================================================

    def process_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> bool:
        """Handles mouse-wheel, keyboard arrow, and scrollbar track navigation.

        Args:
            event: Raw Pygame input event routed from ``TerminalOS``.
            virtual_mouse_pos: Cursor coordinates mapped to the 320x180 canvas.

        Returns:
            ``True`` if a scroll event was consumed, ``False`` otherwise.
        """
        total_items = len(self.projects)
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
    # UNIFIED RENDERING PIPELINE (HIGH-RES PROJECTION & 320x180 FALLBACK)
    # ==========================================================================

    def _draw(self, surface: pygame.Surface, ctx: RenderContext) -> None:
        """Renders project cards, progress bars, scrollbar, and hover tooltip."""
        if self._dirty or id(self.save_manager) != self._last_save_manager_id:
            self._refresh_unlocked()

        fonts = get_font_cache()
        hovered_project: Optional[Dict[str, Any]] = None

        f_body = fonts.get("small", ctx)
        f_bold = fonts.get("bold", ctx)
        f_title = fonts.get("heading", ctx)
        f_status = fonts.get("bold", ctx)

        radius = max(3, int(1.5 * ctx.scale)) if ctx.high_res else 2
        title_y_off = max(2, int(1.6 * ctx.scale)) if ctx.high_res else 2
        desc_y_off = ctx.sh(9.0) if ctx.high_res else 9
        bar_y_off = ctx.sh(16.5) if ctx.high_res else 16
        bar_h = max(3, ctx.sh(2.0)) if ctx.high_res else 2
        bar_radius = max(1, bar_h // 2) if ctx.high_res else 0

        items_source: List[Union[CommunityProject, Dict[str, Any]]] = (
            list(self.projects) if self.projects else list(self.all_achievements)
        )
        total_items = len(items_source)
        max_scroll = max(0, total_items - self.max_visible_rows)
        self.scroll_offset = max(0, min(self.scroll_offset, max_scroll))
        visible_items = items_source[
            self.scroll_offset : self.scroll_offset + self.max_visible_rows
        ]

        for idx, ach in enumerate(visible_items):
            info = self._get_project_display_data(ach)
            status = info["status"]
            vy = self.start_y + (idx * self.row_height)
            v_card_rect = pygame.Rect(
                self.start_x, vy, self.card_width, self.card_height
            )
            card_rect = ctx.project_rect(v_card_rect)

            is_hovered = v_card_rect.collidepoint(ctx.mouse_pos)
            if is_hovered:
                hovered_project = info

            # 4-State card surface & border styling
            if status == "COMPLETED":
                card_bg = (232, 248, 236) if not is_hovered else (220, 244, 226)
                border_col = (46, 125, 50)
                badge_bg = (46, 125, 50)
                badge_text = "OK"
                badge_fg = (255, 255, 255)
            elif status == "ACCEPTED":
                card_bg = (254, 249, 235) if not is_hovered else (255, 244, 218)
                border_col = (205, 148, 36)
                badge_bg = (218, 155, 32)
                badge_text = "ACT"
                badge_fg = (255, 255, 255)
            elif status == "AVAILABLE":
                card_bg = (247, 251, 248) if not is_hovered else (238, 247, 240)
                border_col = (120, 165, 132)
                badge_bg = (72, 130, 92)
                badge_text = "NEW"
                badge_fg = (255, 255, 255)
            else:
                card_bg = (236, 237, 235) if not is_hovered else (230, 232, 230)
                border_col = (182, 186, 182)
                badge_bg = (165, 170, 168)
                badge_text = "LCK"
                badge_fg = (255, 255, 255)

            pygame.draw.rect(surface, card_bg, card_rect, border_radius=radius)
            pygame.draw.rect(
                surface,
                border_col,
                card_rect,
                width=ctx.border_w,
                border_radius=radius,
            )

            # Left status badge
            badge_w = ctx.sw(18) if ctx.high_res else 16
            badge_h = max(8, card_rect.height - (ctx.sh(5) if ctx.high_res else 4))
            badge_x = card_rect.x + (ctx.sw(2.5) if ctx.high_res else 2)
            badge_y = card_rect.y + (card_rect.height - badge_h) // 2
            badge_rect = pygame.Rect(badge_x, badge_y, badge_w, badge_h)
            pygame.draw.rect(surface, badge_bg, badge_rect, border_radius=radius)

            badge_surf = f_bold.render(badge_text, ctx.antialias, badge_fg)
            surface.blit(
                badge_surf,
                (
                    badge_rect.centerx - badge_surf.get_width() // 2,
                    badge_rect.centery - badge_surf.get_height() // 2,
                ),
            )

            # Right-aligned funding/lock status readout
            if status == "COMPLETED":
                prog_str = "FUNDED"
                prog_col = self.color_unlocked
            elif status == "ACCEPTED":
                prog_str = f"${info['invested']:,}/${info['goal']:,}"
                prog_col = (180, 120, 20)
            elif status == "AVAILABLE":
                prog_str = f"${info['goal']:,}"
                prog_col = (75, 110, 95)
            else:
                prog_str = f"LOCKED (T{info['tier']})"
                prog_col = self.color_locked

            prog_surf = f_status.render(prog_str, ctx.antialias, prog_col)
            right_margin = ctx.sw(3.5) if ctx.high_res else 3
            prog_x = card_rect.right - right_margin - prog_surf.get_width()
            surface.blit(prog_surf, (prog_x, card_rect.y + title_y_off))

            # Project title
            text_x = badge_rect.right + (ctx.sw(3.5) if ctx.high_res else 3)
            max_title_w = max(12, prog_x - text_x - (ctx.sw(3) if ctx.high_res else 2))
            title_col = (
                self.color_unlocked
                if status == "COMPLETED"
                else (self.color_locked if status == "LOCKED" else self.color_title)
            )
            title_txt = fit_text(info["title"], f_title, max_title_w, ellipsis=True)
            surface.blit(
                f_title.render(title_txt, ctx.antialias, title_col),
                (text_x, card_rect.y + title_y_off),
            )

            # Subtitle line (lock reason if gated, otherwise project description)
            max_desc_w = max(
                12, card_rect.right - right_margin - text_x
            )
            subtitle_raw = (
                info["lock_reason"]
                if (status == "LOCKED" and info["lock_reason"])
                else info["desc"]
            )
            subtitle_col = (145, 95, 70) if status == "LOCKED" else self.color_desc
            desc_txt = fit_text(subtitle_raw, f_body, max_desc_w, ellipsis=True)
            surface.blit(
                f_body.render(desc_txt, ctx.antialias, subtitle_col),
                (text_x, card_rect.y + desc_y_off),
            )

            # Bottom horizontal funding progress bar
            bar_x = text_x
            bar_w = max(12, card_rect.right - right_margin - bar_x)
            bar_y = min(card_rect.bottom - bar_h - 2, card_rect.y + bar_y_off)
            bar_bg_rect = pygame.Rect(bar_x, bar_y, bar_w, bar_h)
            pygame.draw.rect(
                surface, (212, 222, 214), bar_bg_rect, border_radius=bar_radius
            )

            ratio = min(1.0, max(0.0, info["invested"] / float(info["goal"])))
            if status == "COMPLETED":
                ratio = 1.0
            fill_w = int(bar_w * ratio)
            if fill_w > 0:
                fill_col = (
                    (46, 125, 50) if status == "COMPLETED" else (218, 155, 32)
                )
                pygame.draw.rect(
                    surface,
                    fill_col,
                    pygame.Rect(bar_x, bar_y, fill_w, bar_h),
                    border_radius=bar_radius,
                )

        # Proportional scrollbar when projects exceed visible capacity
        v_track_rect = pygame.Rect(
            self.start_x + self.card_width + 3,
            self.start_y,
            3,
            (self.max_visible_rows * self.row_height) - 3,
        )
        draw_scrollbar(
            surface,
            ctx,
            v_track_rect,
            visible_span=self.max_visible_rows,
            total_span=total_items,
            scroll_offset=self.scroll_offset,
            track_color=(210, 215, 210),
            thumb_color=(120, 160, 120),
        )

        # Render hover detail popup above cards when hovering an entry
        if hovered_project is not None:
            self._draw_tooltip(surface, hovered_project, ctx)

    def _draw_tooltip(
        self, surface: pygame.Surface, info: Dict[str, Any], ctx: RenderContext
    ) -> None:
        """Renders a CRT-clamped hover popup with lifecycle status, lock gates, and perks."""
        fonts = get_font_cache()
        f_tip_title = fonts.get("heading", ctx)
        f_tip_body = fonts.get("small", ctx)

        pad = ctx.sw(4.5) if ctx.high_res else 4
        tooltip_w = ctx.sw(152) if ctx.high_res else 148
        inner_w = max(24, tooltip_w - (pad * 2))

        title_h = f_tip_title.get_height() + (max(2, int(0.8 * ctx.scale)) if ctx.high_res else 1)
        line_h = f_tip_body.get_height() + (max(1, int(0.5 * ctx.scale)) if ctx.high_res else 1)
        div_pad_top = max(2, int(0.8 * ctx.scale)) if ctx.high_res else 1
        div_pad_bot = max(3, int(1.2 * ctx.scale)) if ctx.high_res else 2
        perk_gap = max(2, int(1.0 * ctx.scale)) if ctx.high_res else 2

        status = info["status"]
        notice_lines: List[str] = []
        notice_color: ColorRGB = (150, 85, 55)

        if status == "LOCKED" and info["lock_reason"]:
            notice_lines = wrap_text(info["lock_reason"], f_tip_body, inner_w)
            notice_color = (165, 65, 55)
        elif status == "AVAILABLE":
            notice_lines = wrap_text(
                "Visit the town sponsor to accept and fund this project.",
                f_tip_body,
                inner_w,
            )
            notice_color = (60, 115, 85)

        wrapped_desc = wrap_text(info["desc"], f_tip_body, inner_w)
        perk_label = (
            f"{info['perk_name']}: {info['perk']}"
            if info["perk_name"] and info["perk"]
            else (info["perk"] or info["perk_name"])
        )
        perk_prefix = "Active Perk: " if status == "COMPLETED" else "Reward Perk: "
        wrapped_perk = (
            wrap_text(f"{perk_prefix}{perk_label}", f_tip_body, inner_w)
            if perk_label
            else []
        )

        # Compute dynamic popup height from wrapped sections
        tooltip_h = (pad * 2) + title_h + line_h + div_pad_top + ctx.divider_w + div_pad_bot
        if notice_lines:
            tooltip_h += (len(notice_lines) * line_h) + perk_gap
        tooltip_h += len(wrapped_desc) * line_h
        if wrapped_perk:
            tooltip_h += perk_gap + (len(wrapped_perk) * line_h)

        # Anchor near virtual cursor and clamp inside inner CRT glass bezel
        smx = ctx.sx(ctx.mouse_pos[0])
        smy = ctx.sy(ctx.mouse_pos[1])
        px = smx + (ctx.sw(6) if ctx.high_res else 8)
        py = smy + (ctx.sh(6) if ctx.high_res else 8)

        min_x = ctx.sx(self.screen_bounds.left + 2)
        max_x = ctx.sx(self.screen_bounds.right - 2)
        min_y = ctx.sy(self.screen_bounds.top + 2)
        max_y = ctx.sy(self.screen_bounds.bottom - 2)

        if px + tooltip_w > max_x:
            px = smx - tooltip_w - (ctx.sw(5) if ctx.high_res else 6)
        if py + tooltip_h > max_y:
            py = smy - tooltip_h - (ctx.sh(5) if ctx.high_res else 6)

        px = max(min_x, min(px, max_x - tooltip_w))
        py = max(min_y, min(py, max_y - tooltip_h))

        box_rect = pygame.Rect(px, py, tooltip_w, tooltip_h)
        shadow_offset = max(2, int(0.8 * ctx.scale)) if ctx.high_res else 1

        shadow_surf = pygame.Surface(box_rect.size, pygame.SRCALPHA)
        shadow_surf.fill((0, 0, 0, 115))
        surface.blit(shadow_surf, (px + shadow_offset, py + shadow_offset))

        pygame.draw.rect(surface, (252, 250, 242), box_rect, border_radius=ctx.inner_radius)
        pygame.draw.rect(
            surface,
            (20, 60, 25),
            box_rect,
            width=ctx.border_w,
            border_radius=ctx.inner_radius,
        )

        cx = px + pad
        cy = py + pad

        # Project title header
        fitted_title = fit_text(info["title"], f_tip_title, inner_w, ellipsis=True)
        surface.blit(
            f_tip_title.render(fitted_title, ctx.antialias, self.color_title),
            (cx, cy),
        )
        cy += title_h

        # Tier & lifecycle status subtitle
        if status == "COMPLETED":
            status_line = f"Tier {info['tier']} | Status: FUNDED"
            status_color = self.color_unlocked
        elif status == "ACCEPTED":
            status_line = (
                f"Tier {info['tier']} | Funded: ${info['invested']:,}/${info['goal']:,}"
            )
            status_color = (180, 120, 20)
        elif status == "AVAILABLE":
            status_line = f"Tier {info['tier']} | Goal: ${info['goal']:,} (Unaccepted)"
            status_color = (75, 110, 95)
        else:
            status_line = f"Tier {info['tier']} | Status: LOCKED"
            status_color = self.color_locked

        surface.blit(
            f_tip_body.render(status_line, ctx.antialias, status_color),
            (cx, cy),
        )
        cy += line_h + div_pad_top

        # Horizontal divider
        pygame.draw.line(
            surface,
            (180, 200, 185),
            (cx, cy),
            (px + tooltip_w - pad, cy),
            width=ctx.divider_w,
        )
        cy += div_pad_bot

        # Lock gate / acceptance notice
        if notice_lines:
            for n_line in notice_lines:
                surface.blit(
                    f_tip_body.render(n_line, ctx.antialias, notice_color),
                    (cx, cy),
                )
                cy += line_h
            cy += perk_gap

        # Description & bonus perk lines
        for d_line in wrapped_desc:
            surface.blit(
                f_tip_body.render(d_line, ctx.antialias, self.color_desc),
                (cx, cy),
            )
            cy += line_h

        if wrapped_perk:
            cy += perk_gap
            for p_line in wrapped_perk:
                surface.blit(
                    f_tip_body.render(p_line, ctx.antialias, (0, 100, 150)),
                    (cx, cy),
                )
                cy += line_h

    # ==========================================================================
    # DUAL-PASS PUBLIC ENTRY POINTS (BaseTerminalView CONTRACT)
    # ==========================================================================

    def render(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        **kwargs: Any,
    ) -> None:
        """Pass 1: Fallback 320x180 render when invoked standalone without ``render_high_res``."""
        self._draw(surface, RenderContext.for_fallback(virtual_mouse_pos))

    def render_high_res(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        scale: float = 1.0,
        offset: Tuple[int, int] = (0, 0),
    ) -> None:
        """Pass 2: Projects crisp 1:1 native typography and project cards onto ``surface``."""
        ctx = RenderContext.for_high_res(virtual_mouse_pos, scale, offset)
        self._draw(surface, ctx)