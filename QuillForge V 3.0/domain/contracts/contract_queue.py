"""Multi-slot contract queue, dedicated NPC special job slot, Free-Writing mode, and autosave timer."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

from domain.contracts.deduplication import job_identity

__all__ = ["AutosaveTriggered", "ContractQueue"]


@dataclass(frozen=True)
class AutosaveTriggered:
    """Typed payload representing a periodic editor autosave snapshot."""

    filename: str
    content: str
    contract: Optional[Dict[str, Any]] = None


class ContractQueue:
    """Manages active editor contracts (up to 3), dedicated special job slot, and autosave timing."""

    MAX_STANDARD_SLOTS: int = 3
    DEFAULT_AUTOSAVE_INTERVAL_MS: int = 300_000

    def __init__(self, emit_callback: Optional[Callable[..., None]] = None) -> None:
        self._emit_callback: Optional[Callable[..., None]] = emit_callback
        self.active_contracts: List[Dict[str, Any]] = []
        self.active_contract_index: Optional[int] = None  # None = Free Writing Mode
        self.special_contract: Optional[Dict[str, Any]] = None
        self.special_slot_selected: bool = False
        self.current_filename: str = "untitled_draft"
        self.autosave_timer: int = 0
        self.autosave_interval: int = self.DEFAULT_AUTOSAVE_INTERVAL_MS

    # ------------------------------------------------------------------
    # Active Selection & EventBus Bridge
    # ------------------------------------------------------------------

    @property
    def is_special_slot_active(self) -> bool:
        """True when the dedicated NPC Special Commission slot is selected."""
        return bool(self.special_slot_selected and self.special_contract is not None)

    @property
    def active_contract(self) -> Optional[Dict[str, Any]]:
        """Currently selected contract payload, or None in Free-Writing Mode."""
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
        """Selects standard contract slot ``index`` (0..2) if occupied."""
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
        """Forwards an event emission through ``self._emit_callback`` if bound."""
        if self._emit_callback is not None:
            self._emit_callback(event_name, **kwargs)

    def notify_contracts_updated(self) -> None:
        """Broadcasts ``ACTIVE_CONTRACTS_UPDATED`` so persistence layers save the current queue."""
        self._emit("ACTIVE_CONTRACTS_UPDATED", contracts=self.active_contracts)

    # ------------------------------------------------------------------
    # Dedicated Special Commission Slot Lifecycle
    # ------------------------------------------------------------------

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

    # ------------------------------------------------------------------
    # Standard Contract Slot Lifecycle (Hydrate, Add, Abandon, Complete)
    # ------------------------------------------------------------------

    def set_active_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        """Replaces the active standard contract queue (e.g., when hydrating from SaveManager)."""
        self.active_contracts = list(contracts) if contracts else []
        if self.is_special_slot_active:
            self.active_contract_index = None
        else:
            self.active_contract_index = 0 if self.active_contracts else None

    def add_contract(
        self, contract: Dict[str, Any], abandon_oldest: bool = False
    ) -> None:
        """Adds ``contract`` to the appropriate slot and selects it as active."""
        if contract.get("is_special_job") or contract.get("special_job_id"):
            self.set_special_contract(contract, select=True)
            return

        incoming_id, incoming_pub, incoming_topic = job_identity(contract)
        for idx, existing in enumerate(self.active_contracts):
            ex_id, ex_pub, ex_topic = job_identity(existing)
            if (incoming_id and incoming_id == ex_id) or (
                incoming_topic
                and incoming_pub == ex_pub
                and incoming_topic == ex_topic
            ):
                self.special_slot_selected = False
                self.active_contract_index = idx
                return

        if len(self.active_contracts) >= self.MAX_STANDARD_SLOTS:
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
                max(0, self.active_contract_index - 1)
                if self.active_contracts
                else None
            )
            self.notify_contracts_updated()

    def remove_completed_contract(self, contract: Dict[str, Any]) -> None:
        """Removes a submitted/completed ``contract`` from its slot and clamps selection."""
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
        for idx, candidate in enumerate(self.active_contracts):
            if candidate.get("id") == target_id or candidate == contract:
                self.active_contracts.pop(idx)
                break

        if self.active_contracts:
            self.active_contract_index = min(
                len(self.active_contracts) - 1,
                max(0, (self.active_contract_index or 0) - 1),
            )
        else:
            self.active_contract_index = None
        self.notify_contracts_updated()

    # ------------------------------------------------------------------
    # Periodic Autosave Timer
    # ------------------------------------------------------------------

    def update(self, dt: int, editor_text: str) -> None:
        """Advances the autosave timer while ``editor_text`` contains non-whitespace content."""
        if editor_text.strip():
            self.autosave_timer += dt
            if self.autosave_timer >= self.autosave_interval:
                self.trigger_autosave(editor_text)

    def trigger_autosave(self, editor_text: str) -> None:
        """Emits ``AUTOSAVE_TRIGGERED`` with the current draft state and resets the timer."""
        self._emit(
            "AUTOSAVE_TRIGGERED",
            filename=self.current_filename,
            content=editor_text,
            contract=self.active_contract,
        )
        self.autosave_timer = 0