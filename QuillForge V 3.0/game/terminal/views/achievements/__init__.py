"""Community Progress (3.Community tab) UI view, state sync, and card renderers."""

from game.terminal.views.achievements.achievements_view import (
    CRT_GLASS_RECT,
    AchievementsView,
)
from game.terminal.views.achievements.card_renderer import (
    DEFAULT_COMMUNITY_PALETTE,
    CommunityPalette,
    render_project_card,
    render_project_tooltip,
)
from game.terminal.views.achievements.catalog_sync import (
    FALLBACK_PROJECTS,
    ProjectDisplayData,
    ProjectProgressTracker,
)

__all__ = [
    "AchievementsView",
    "CRT_GLASS_RECT",
    "CommunityPalette",
    "DEFAULT_COMMUNITY_PALETTE",
    "render_project_card",
    "render_project_tooltip",
    "FALLBACK_PROJECTS",
    "ProjectDisplayData",
    "ProjectProgressTracker",
]