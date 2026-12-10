"""Multi-slot contract queue, dedicated NPC special job slot, Free-Writing mode, and autosave timer.

`ContractQueue` isolates active publisher contract management from `EditorView`'s
rendering and keyboard-input loops. It enforces the 3-slot active publisher job
limit, maintains a separate dedicated 1-slot buffer for an active NPC Special
Commission (`special_contract`), tracks Free-Writing Mode, maintains the active
local draft filename, and fires periodic autosave events via an injected callback.

EventBus Emissions (via `emit_callback`):
    * `ACTIVE_CONTRACTS_UPDATED`: Emitted with `contracts=self.active_contracts`
      whenever standard contracts are added, abandoned, or completed so `SaveManager`
      stays synced.
    * `SPECIAL_JOB_ABANDONED`: Emitted with `job_id` when the player abandons an
      active NPC special commission from the editor.
    * `AUTOSAVE_TRIGGERED`: Emitted with `filename`, `content`, and `contract` once
      non-empty buffer edits accumulate `autosave_interval` milliseconds.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

__all__ = ["ContractQueue"]


class ContractQueue:
    """Manages active editor contracts (up to 3), dedicated special job slot, and autosave timing.

    Attributes:
        active_contracts: Ordered list of up to 3 accepted standard contract dictionaries.
        active_contract_index: Index into `active_contracts`, or `None` when in Free-Writing
            Mode or when the dedicated Special Commission slot is selected.
        special_contract: Active NPC Special Commission contract dictionary, or `None`.
        special_slot_selected: True when the player is actively drafting for `special_contract`.
        current_filename: Active draft filename stem used for autosaves and save dialogs.
        autosave_timer: Accumulated elapsed milliseconds since the last autosave.
        autosave_interval: Milliseconds of active drafting between autosaves (default 300,000 ms).
    """

    def __init__(self, emit_callback: Optional[Callable[..., None]] = None) -> None:
        """Initializes an empty contract queue in Free-Writing Mode.

        Args:
            emit_callback: Optional function matching `EventBus.emit(event_name, **kwargs)`.
        """
        self._emit_callback: Optional[Callable[..., None]] = emit_callback
        self.active_contracts: List[Dict[str, Any]] = []
        self.active_contract_index: Optional[int] = None  # None = Free Writing Mode
        self.special_contract: Optional[Dict[str, Any]] = None
        self.special_slot_selected: bool = False
        self.current_filename: str = "untitled_draft"
        self.autosave_timer: int = 0
        self.autosave_interval: int = 300000  # 5 minutes in milliseconds

    # ======================================================================
    # Active Selection & EventBus Bridge
    # ======================================================================

    @property
    def is_special_slot_active(self) -> bool:
        """bool: True when the dedicated NPC Special Commission slot is selected."""
        return bool(self.special_slot_selected and self.special_contract is not None)

    @property
    def active_contract(self) -> Optional[Dict[str, Any]]:
        """Optional[Dict[str, Any]]: Currently selected contract payload, or `None` in Free Mode."""
        if self.special_slot_selected and self.special_contract is not None:
            return self.special_contract
        if (
            self.active_contract_index is not None
            and 0 <= self.active_contract_index < len(self.active_contracts)
        ):
            return self.active_contracts[self.active_contract_index]
        return None

    def select_free_mode(self) -> None:
        """Switches the editor into Free-Writing Mode (no active contract)."""
        self.special_slot_selected = False
        self.active_contract_index = None

    def select_contract_slot(self, index: int) -> bool:
        """Selects standard contract slot `index` (0..2) if occupied."""
        if 0 <= index < len(self.active_contracts):
            self.special_slot_selected = False
            self.active_contract_index = index
            return True
        return False

    def select_special_slot(self) -> bool:
        """Selects the dedicated NPC Special Commission slot if occupied."""
        if self.special_contract is not None:
            self.special_slot_selected = True
            self.active_contract_index = None
            return True
        return False

    def _emit(self, event_name: str, **kwargs: Any) -> None:
        """Forwards an event emission through `self._emit_callback` if bound."""
        if self._emit_callback:
            self._emit_callback(event_name, **kwargs)

    def notify_contracts_updated(self) -> None:
        """Broadcasts `ACTIVE_CONTRACTS_UPDATED` so persistence layers save the current queue."""
        self._emit("ACTIVE_CONTRACTS_UPDATED", contracts=self.active_contracts)

    # ======================================================================
    # Dedicated Special Commission Slot Lifecycle
    # ======================================================================

    def set_special_contract(
        self, contract: Optional[Dict[str, Any]], select: bool = True
    ) -> None:
        """Sets or clears the dedicated NPC Special Commission contract slot."""
        if isinstance(contract, dict) and contract:
            self.special_contract = dict(contract)
            if select:
                self.special_slot_selected = True
                self.active_contract_index = None
        else:
            self.clear_special_contract()

    def clear_special_contract(self) -> None:
        """Clears the dedicated NPC Special Commission slot and falls back cleanly."""
        was_selected = self.special_slot_selected
        self.special_contract = None
        self.special_slot_selected = False
        if was_selected and self.active_contract_index is None:
            self.active_contract_index = 0 if self.active_contracts else None

    # ======================================================================
    # Standard Contract Slot Lifecycle (Hydrate, Add, Abandon, Complete)
    # ======================================================================

    def set_active_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        """Replaces the active standard contract queue (e.g., when hydrating from `SaveManager`).

        Args:
            contracts: Persisted list of active standard contract dictionaries.
        """
        self.active_contracts = list(contracts) if contracts else []
        if self.is_special_slot_active:
            self.active_contract_index = None
        else:
            self.active_contract_index = 0 if self.active_contracts else None

    def add_contract(self, contract: Dict[str, Any], abandon_oldest: bool = False) -> None:
        """Adds `contract` to the appropriate slot and selects it as active.

        NPC Special Commissions (`is_special_job` / `special_job_id`) route to the
        dedicated `special_contract` slot without consuming the 3-slot publisher
        contract limit. Standard contracts populate `active_contracts` (up to 3).

        Args:
            contract: Contract dictionary accepted from the job board or an NPC.
            abandon_oldest: When `True` and all 3 standard slots are occupied, evicts
                index `0` (FIFO) to make room; otherwise ignores the addition when full.
        """
        if contract.get("is_special_job") or contract.get("special_job_id"):
            self.set_special_contract(contract, select=True)
            return

        for idx, existing in enumerate(self.active_contracts):
            if existing.get("id") == contract.get("id") or (
                existing.get("publisher") == contract.get("publisher")
                and existing.get("topic") == contract.get("topic")
            ):
                self.special_slot_selected = False
                self.active_contract_index = idx
                return

        if len(self.active_contracts) >= 3:
            if abandon_oldest:
                self.active_contracts.pop(0)
            else:
                return

        self.special_slot_selected = False
        self.active_contracts.append(contract)
        self.active_contract_index = len(self.active_contracts) - 1
        self.notify_contracts_updated()

    def abandon_current_contract(self) -> None:
        """Removes the currently selected contract (special or standard) and shifts focus."""
        if self.is_special_slot_active and self.special_contract is not None:
            job_id = str(
                self.special_contract.get("special_job_id")
                or self.special_contract.get("id")
                or ""
            )
            self.clear_special_contract()
            if job_id:
                self._emit("SPECIAL_JOB_ABANDONED", job_id=job_id)
            return

        if (
            self.active_contract_index is not None
            and 0 <= self.active_contract_index < len(self.active_contracts)
        ):
            self.active_contracts.pop(self.active_contract_index)
            self.active_contract_index = (
                max(0, self.active_contract_index - 1) if self.active_contracts else None
            )
            self.notify_contracts_updated()

    def remove_completed_contract(self, contract: Dict[str, Any]) -> None:
        """Removes a submitted/completed `contract` from its slot and clamps selection.

        Args:
            contract: Submitted contract payload matched by `id` or value equality.
        """
        is_special = bool(
            contract.get("is_special_job")
            or contract.get("special_job_id")
            or (
                self.special_contract is not None
                and contract.get("id") == self.special_contract.get("id")
            )
        )
        if is_special:
            self.clear_special_contract()
            return

        target_id = contract.get("id")
        for i, c in enumerate(self.active_contracts):
            if c.get("id") == target_id or c == contract:
                self.active_contracts.pop(i)
                break

        if self.active_contracts:
            self.active_contract_index = min(
                len(self.active_contracts) - 1,
                max(0, (self.active_contract_index or 0) - 1),
            )
        else:
            self.active_contract_index = None
        self.notify_contracts_updated()

    # ======================================================================
    # Periodic Autosave Timer
    # ======================================================================

    def update(self, dt: int, editor_text: str) -> None:
        """Advances the autosave timer while `editor_text` contains non-whitespace content.

        Args:
            dt: Frame delta time in milliseconds.
            editor_text: Current manuscript string from `ManuscriptBuffer`.
        """
        if editor_text.strip():
            self.autosave_timer += dt
            if self.autosave_timer >= self.autosave_interval:
                self.trigger_autosave(editor_text)

    def trigger_autosave(self, editor_text: str) -> None:
        """Emits `AUTOSAVE_TRIGGERED` with the current draft state and resets the timer."""
        self._emit(
            "AUTOSAVE_TRIGGERED",
            filename=self.current_filename,
            content=editor_text,
            contract=self.active_contract,
        )
        self.autosave_timer = 0