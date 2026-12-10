from __future__ import annotations
from typing import Any, Dict, List, Optional, Sequence, Tuple
import pygame


class CollisionSystem:
    """Evaluates walkable polygons and solid AABB colliders for any loaded map."""

    def __init__(
        self,
        walkable_polygons: List[Dict[str, Any]],
        solid_rects: List[pygame.Rect],
    ):
        self.walkable_polygons = walkable_polygons
        self.solid_rects = solid_rects

    def is_point_walkable(self, point: Tuple[float, float]) -> bool:
        if not self.walkable_polygons:
            return True

        px, py = point
        for poly_data in self.walkable_polygons:
            if not poly_data.get("walkable", True):
                continue
            pts = poly_data.get("points", [])
            if len(pts) < 3:
                continue

            inside = False
            p1x, p1y = pts[0]
            n = len(pts)
            for i in range(n + 1):
                p2x, p2y = pts[i % n]
                if py > min(p1y, p2y):
                    if py <= max(p1y, p2y):
                        if px <= max(p1x, p2x):
                            if p1y != p2y:
                                xinters = (py - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                            if p1x == p2x or px <= xinters:
                                inside = not inside
                p1x, p1y = p2x, p2y

            if inside:
                return True

        return False

    def get_player_solids(self, npc_rects: Sequence[pygame.Rect]) -> List[pygame.Rect]:
        return list(self.solid_rects) + list(npc_rects)

    def get_npc_solids(
        self,
        target_npc: Any,
        all_npcs: Sequence[Any],
        player_rect: Optional[pygame.Rect],
    ) -> List[pygame.Rect]:
        solids = list(self.solid_rects)
        if player_rect is not None:
            solids.append(player_rect)
        for other in all_npcs:
            if other is not target_npc:
                solids.append(other.rect)
        return solids