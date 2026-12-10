"""Client contract job board tab view coordinator for the 320x180 CRT terminal.

Single Responsibility:
    Coordinates ``ContractPool`` (data loading, tier gating, deduplication, and
    slot replacement) with ``JobBoardRenderer`` (dual-pass index card layout and
    hover tooltips) while managing ``EventBus`` subscriptions and ``GET`` pill
    click emissions.

Architecture & Coupling:
    - Inherits from ``BaseTerminalView`` to implement the standardized dual-pass
      rendering pipeline (Pass 1 320x180 fallback + Pass 2 1:1 native overlay).
    - Delegates contract pool management to ``ContractPool``.
    - Delegates card grid and tooltip rendering to ``JobBoardRenderer``.
    - EventBus Subscriptions:
        * ``DEBUG_REROLL_JOBS``: Refreshes all 6 visible job board slots.
        * ``ACTIVE_CONTRACTS_UPDATED``: Syncs the player's active contract queue
          so queued jobs are excluded from the board and future rolls.
        * ``CONTRACT_ACCEPTED``: Shuffles the accepted contract's board slot
          to a different contract not currently on the board or in the queue.
        * ``CONFIRM_ABANDON_DISMISSED``: Clears pending slot state if the player
          cancels the 3/3 contract replacement modal.
        * ``PROJECT_COMPLETED``: Re-evaluates unlocked publisher tiers when a
          community project finishes funding.
    - EventBus Emissions:
        * ``REQUEST_CONTRACT_ACCEPT``: Emitted when the player clicks a card's
          top-right ``GET`` pill.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional, Tuple

import pygame

from ...core import BaseTerminalView, RenderContext
from .contract_pool import ContractPool
from .job_board_renderer import JobBoardRenderer

try:
    from ....projects import ProjectCatalog
except ImportError:  # pragma: no cover - fallback when executed with root on sys.path
    from modules.projects import ProjectCatalog  # type: ignore

__all__ = ["JobBoardView"]


class JobBoardView(BaseTerminalView):
    """Thin view coordinator pairing ``ContractPool`` and ``JobBoardRenderer``.

    Attributes:
        pool (ContractPool): Manages publishers, prompt pools, tier gating, and visible slots.
        renderer (JobBoardRenderer): Handles dual-pass card rendering, hitboxes, and tooltips.
        save_manager (Optional[Any]): Active ``SaveManager`` reference if supplied.
        project_catalog (Optional[ProjectCatalog]): Active ``ProjectCatalog`` service if supplied.
    """

    # ==========================================================================
    # INITIALIZATION & EVENTBUS WIRING
    # ==========================================================================

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        project_catalog: Optional[ProjectCatalog] = None,
    ) -> None:
        """Initializes renderer, contract pool, and EventBus subscriptions.

        Args:
            event_bus: Optional central pub/sub ``EventBus`` instance.
            save_manager: Optional ``SaveManager`` instance used to resolve unlocked
                publisher tiers via ``ProjectCatalog``.
            project_catalog: Optional shared ``ProjectCatalog`` service instance.
        """
        super().__init__(event_bus)
        self.renderer: JobBoardRenderer = JobBoardRenderer()
        self.pool: ContractPool = ContractPool(
            slot_count=len(self.renderer.job_grid_slots),
            save_manager=save_manager,
            project_catalog=project_catalog,
        )
        self.save_manager: Optional[Any] = self.pool.save_manager
        self.project_catalog: Optional[ProjectCatalog] = self.pool.project_catalog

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
        """Width of each pre-baked index card in virtual pixels (`62`)."""
        return self.renderer.card_w

    @property
    def card_h(self) -> int:
        """Height of each pre-baked index card in virtual pixels (`37`)."""
        return self.renderer.card_h

    @property
    def job_grid_slots(self) -> List[Tuple[int, int]]:
        """Top-left `(x, y)` coordinates of the 6 index card slots in ``job_view.png``."""
        return self.renderer.job_grid_slots

    @property
    def publishers(self) -> List[Dict[str, Any]]:
        """Loaded publisher definitions from ``data/publishers.json``."""
        return self.pool.publishers

    @property
    def all_prompts(self) -> List[Dict[str, Any]]:
        """Deduplicated master pool of contract templates."""
        return self.pool.all_prompts

    @property
    def available_jobs(self) -> List[Dict[str, Any]]:
        """Active unique contracts shown on the 6 board slots."""
        return self.pool.available_jobs

    @available_jobs.setter
    def available_jobs(self, contracts: List[Dict[str, Any]]) -> None:
        """Updates the active visible board contract list."""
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
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """EventBus handler that refreshes all 6 visible job board contracts."""
        self.pool.clear_pending_slot()
        self.pool.reroll()

    def _on_project_completed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Refreshes unlocked publisher tiers when a community project finishes funding."""
        if self.pool.project_catalog is not None:
            self.pool.reroll()

    def _on_active_contracts_updated(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Keeps cached queued contracts synchronized with ``ContractQueue`` updates.

        Args:
            payload: Optional positional dictionary or list payload from ``EventBus``.
            **kwargs: Unpacked EventBus fields (``contracts`` or ``active_contracts``).
        """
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
        """Shuffles the accepted contract's board slot to a different, unqueued job.

        Args:
            payload: Optional positional dictionary payload.
            **kwargs: Unpacked EventBus fields (expects ``contract``).
        """
        data = payload if isinstance(payload, dict) else kwargs
        accepted_contract = data.get("contract")
        self.pool.handle_contract_accepted(accepted_contract=accepted_contract)

    def _on_confirm_abandon_dismissed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Clears pending slot tracking if the player cancels the 3/3 queue warning modal."""
        self.pool.clear_pending_slot()

    # ==========================================================================
    # INPUT HANDLING & DUAL-PASS RENDERING
    # ==========================================================================

    def process_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int] = (0, 0)
    ) -> bool:
        """Intercepts left-click events over each contract card's top-right accept pill.

        Args:
            event: Incoming Pygame event.
            virtual_mouse_pos: Cursor ``(mx, my)`` in 320x180 virtual coordinates.

        Returns:
            ``True`` if an accept pill consumed the click, ``False`` otherwise.
        """
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            clicked_slot = self.renderer.hit_test_accept_pill(
                virtual_mouse_pos,
                len(self.pool.available_jobs),
            )
            if clicked_slot is not None:
                self.pool.pending_accept_slot = clicked_slot
                self.emit(
                    "REQUEST_CONTRACT_ACCEPT",
                    contract=self.pool.clone_job(self.pool.available_jobs[clicked_slot]),
                )
                return True
        return False

    def _draw(self, surface: pygame.Surface, ctx: RenderContext) -> None:
        """Delegates dual-pass card grid and tooltip rendering to ``JobBoardRenderer``.

        Args:
            surface: Target Pygame surface (320x180 virtual or native display).
            ctx: Active ``RenderContext`` specifying pass resolution and mouse position.
        """
        self.renderer.draw(surface, ctx, self.pool.available_jobs)