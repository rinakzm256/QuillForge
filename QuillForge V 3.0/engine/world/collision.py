"""Walkable floor polygon checks and solid collider queries for loaded maps."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import pygame


class CollisionSystem:
    """Evaluates walkable floor boundaries and solid AABB obstacles."""

    def __init__(
        self,
        walkable_polygons: List[Dict[str, Any]],
        solid_rects: List[pygame.Rect],
    ) -> None:
        self.walkable_polygons = walkable_polygons
        self.solid_rects = solid_rects

    def is_point_walkable(self, point: Tuple[float, float]) -> bool:
        """Returns True if the world-space point falls inside any walkable polygon.

        If the active map defines no walkable polygons, all points default to walkable.
        """
        if not self.walkable_polygons:
            return True

        px, py = point
        for poly_data in self.walkable_polygons:
            if not poly_data.get("walkable", True):
                continue

            points = poly_data.get("points", [])
            if len(points) < 3:
                continue

            # Standard ray-casting even-odd rule test against polygon edges.
            inside = False
            p1x, p1y = points[0]
            count = len(points)
            for i in range(count + 1):
                p2x, p2y = points[i % count]
                if py > min(p1y, p2y):
                    if py <= max(p1y, p2y):
                        if px <= max(p1x, p2x):
                            if p1y != p2y:
                                x_intersect = (py - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                            if p1x == p2x or px <= x_intersect:
                                inside = not inside
                p1x, p1y = p2x, p2y

            if inside:
                return True

        return False

    def get_player_solids(self, npc_rects: Sequence[pygame.Rect]) -> List[pygame.Rect]:
        """Returns all map wall colliders plus active NPC hitboxes."""
        return list(self.solid_rects) + list(npc_rects)

    def get_npc_solids(
        self,
        target_npc: Any,
        all_npcs: Sequence[Any],
        player_rect: Optional[pygame.Rect],
    ) -> List[pygame.Rect]:
        """Returns all map wall colliders, the player's hitbox, and other NPC hitboxes."""
        solids = list(self.solid_rects)
        if player_rect is not None:
            solids.append(player_rect)

        for other in all_npcs:
            if other is not target_npc:
                solids.append(other.rect)

        return solids