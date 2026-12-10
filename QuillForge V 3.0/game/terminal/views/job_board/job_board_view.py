"""Client contract job board tab view coordinator for the 320x180 CRT terminal."""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

import pygame

from domain.contracts import ContractPool
from domain.projects import ProjectCatalog
from engine.debug_manager import DebugRerollJobs
from game.terminal.views.job_board.job_board_renderer import JobBoardRenderer
from ui_core.base_view import BaseView
from ui_core.frame_context import FrameContext

__all__ = ["JobBoardView"]


class JobBoardView(BaseView):
    """Thin view coordinator pairing ``ContractPool`` and ``JobBoardRenderer``."""

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        super().__init__(event_bus)
        self.renderer: JobBoardRenderer = JobBoardRenderer()
        self.pool: ContractPool = ContractPool(
            slot_count=len(self.renderer.job_grid_slots),
            save_manager=save_manager,
            project_catalog=project_catalog,
        )
        self.save_manager: Optional[Any] = self.pool.save_manager
        self.project_catalog: Optional[ProjectCatalog] = self.pool.project_catalog

        self.subscribe(DebugRerollJobs, self._on_debug_reroll)
        self.subscribe("DEBUG_REROLL_JOBS", self._on_debug_reroll)
        self.subscribe("ACTIVE_CONTRACTS_UPDATED", self._on_active_contracts_updated)
        self.subscribe("CONTRACT_ACCEPTED", self._on_contract_accepted)
        self.subscribe("CONFIRM_ABANDON_DISMISSED", self._on_confirm_abandon_dismissed)
        self.subscribe("PROJECT_COMPLETED", self._on_project_completed)

    # ==========================================================================
    # BACKWARD-COMPATIBLE PROPERTIES & PUBLIC API
    # ==========================================================================

    @property
    def card_w(self) -> int:
        return self.renderer.card_w

    @property
    def card_h(self) -> int:
        return self.renderer.card_h

    @property
    def job_grid_slots(self) -> List[Tuple[int, int]]:
        return self.renderer.job_grid_slots

    @property
    def publishers(self) -> List[Dict[str, Any]]:
        return self.pool.publishers

    @property
    def all_prompts(self) -> List[Dict[str, Any]]:
        return self.pool.all_prompts

    @property
    def available_jobs(self) -> List[Dict[str, Any]]:
        return self.pool.available_jobs

    @available_jobs.setter
    def available_jobs(self, contracts: List[Dict[str, Any]]) -> None:
        self.pool.available_jobs = contracts

    def set_save_manager(
        self,
        save_manager: Optional[Any],
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Attaches or updates ``SaveManager`` / ``ProjectCatalog`` and refreshes tier-gated jobs."""
        self.pool.set_save_manager(save_manager, project_catalog=project_catalog)
        self.save_manager = self.pool.save_manager
        self.project_catalog = self.pool.project_catalog

    def set_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        """Sets visible board contracts directly without duplicates (capped at 6 items)."""
        self.pool.set_contracts(contracts)

    def reroll_jobs(self) -> None:
        """Randomly samples up to 6 unique unlocked jobs with distinct topics."""
        self.pool.reroll()

    def replace_job_at_slot(
        self,
        slot_index: int,
        accepted_job: Optional[Dict[str, Any]] = None,
    ) -> bool:
        """Replaces the contract at ``slot_index`` with a new non-duplicate, unqueued contract."""
        return self.pool.replace_slot(slot_index, accepted_job=accepted_job)

    def sync_queued_contracts(self, contracts: Iterable[Dict[str, Any]]) -> None:
        """Updates the cached list of queued contracts and shuffles away any board collisions."""
        self.pool.sync_queued_contracts(contracts)

    # ==========================================================================
    # EVENTBUS HANDLERS
    # ==========================================================================

    def _on_debug_reroll(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        self.pool.clear_pending_slot()
        self.pool.reroll()

    def _on_project_completed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        if self.pool.project_catalog is not None:
            self.pool.reroll()

    def _on_active_contracts_updated(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        if isinstance(payload, list):
            contracts = payload
        else:
            data = payload if isinstance(payload, dict) else kwargs
            contracts = data.get("contracts", data.get("active_contracts", []))

        if isinstance(contracts, list):
            self.pool.sync_queued_contracts(contracts)

    def _on_contract_accepted(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        data = payload if isinstance(payload, dict) else kwargs
        accepted_contract = data.get("contract")
        self.pool.handle_contract_accepted(accepted_contract=accepted_contract)

    def _on_confirm_abandon_dismissed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        self.pool.clear_pending_slot()

    # ==========================================================================
    # INPUT HANDLING & SINGLE-PASS RENDERING
    # ==========================================================================

    def process_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int] = (0, 0)
    ) -> bool:
        """Intercepts left-click events over each contract card's top-right accept pill."""
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            clicked_slot = self.renderer.hit_test_accept_pill(
                virtual_mouse_pos,
                len(self.pool.available_jobs),
            )
            if clicked_slot is not None:
                self.pool.pending_accept_slot = clicked_slot
                self.emit(
                    "REQUEST_CONTRACT_ACCEPT",
                    contract=self.pool.clone_job(
                        self.pool.available_jobs[clicked_slot]
                    ),
                )
                return True
        return False

    def draw(self, frame: FrameContext) -> None:
        """Renders the 6-card job board grid and hover tooltip in a single pass."""
        self.renderer.draw(frame, self.pool.available_jobs)

    # ==========================================================================
    # LEGACY DUAL-PASS COMPATIBILITY SHIMS
    # ==========================================================================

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

    def render(
        self,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        **kwargs: Any,
    ) -> None:
        """Legacy Pass 1 320x180 fallback shim."""
        self.draw(FrameContext.for_fallback(surface, virtual_mouse_pos))