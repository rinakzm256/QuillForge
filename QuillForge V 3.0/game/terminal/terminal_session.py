"""Coordinator for CRT terminal contracts, manuscript submissions, and child modals."""

from __future__ import annotations

import inspect
from typing import Any, Callable, Dict, List, Optional

from domain.evaluation import SimulatedJudge
from domain.npc import SpecialJobCatalog
from domain.persistence import SaveSlotReset, SpecialJobCompleted, SpecialJobUpdated
from domain.projects import ProjectCatalog
from engine.file_io_manager import FileIOManager
from game.terminal.modals import (
    ConfirmAbandonModal,
    ConfirmDeleteModal,
    EvaluationModal,
    FileBrowserModal,
    SaveAsModal,
)

__all__ = ["TerminalSession", "GRADE_SCORES"]

GRADE_SCORES: Dict[str, int] = {
    "S": 95,
    "A": 85,
    "B": 75,
    "C": 65,
    "D": 55,
}


class TerminalSession:
    """Manages domain services, submission state, and modal workflows for TerminalOS."""

    def __init__(
        self,
        event_bus: Optional[Any],
        save_manager: Optional[Any],
        views: Dict[str, Any],
        on_switch_tab: Callable[[str], None],
    ) -> None:
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.views = views
        self._on_switch_tab = on_switch_tab

        # Shared domain services
        self.project_catalog: Optional[ProjectCatalog] = (
            ProjectCatalog(save_manager) if save_manager is not None else None
        )
        self.special_job_catalog: Optional[SpecialJobCatalog] = (
            SpecialJobCatalog(save_manager) if save_manager is not None else None
        )
        self.judge: SimulatedJudge = SimulatedJudge(
            save_manager, self.project_catalog
        )
        self.file_io_manager: FileIOManager = FileIOManager(self.event_bus)

        # Active child modal stack state (ordered bottom-to-top)
        self.modal: Optional[EvaluationModal] = None
        self.file_browser_modal: Optional[FileBrowserModal] = None
        self.save_as_modal: Optional[SaveAsModal] = None
        self.confirm_abandon_modal: Optional[ConfirmAbandonModal] = None
        self.confirm_delete_modal: Optional[ConfirmDeleteModal] = None

        # Active submission snapshot
        self.current_submitted_filename: str = ""
        self.current_submitted_text: str = ""
        self.current_submitted_contract: Optional[Dict[str, Any]] = None

        self._register_event_subscriptions()

    @staticmethod
    def _extract_payload(
        payload: Optional[Any], kwargs: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Normalizes EventBus payloads supporting dataclass objects, dicts, or kwargs."""
        if isinstance(payload, dict):
            return payload
        if payload is not None and hasattr(payload, "__dict__"):
            return vars(payload)
        return kwargs

    @staticmethod
    def _invoke_with_supported_kwargs(
        func: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> Any:
        """Calls ``func(*args, **filtered_kwargs)`` passing only accepted parameters."""
        try:
            sig = inspect.signature(func)
            accepts_var_kw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in sig.parameters.values()
            )
            if accepts_var_kw:
                return func(*args, **kwargs)
            filtered = {k: v for k, v in kwargs.items() if k in sig.parameters}
            return func(*args, **filtered)
        except (TypeError, ValueError):
            return func(*args)

    def _register_event_subscriptions(self) -> None:
        """Subscribes to terminal workflow actions and typed domain state events."""
        if not (self.event_bus and hasattr(self.event_bus, "subscribe")):
            return

        subscriptions: List[tuple[Any, Callable[..., Any]]] = [
            ("REQUEST_CONTRACT_ACCEPT", self._on_request_contract_accept),
            ("CONTRACT_ACCEPTED", self._on_contract_accepted),
            ("SUBMIT_MANUSCRIPT", self._on_submit_manuscript),
            ("EVALUATION_DISMISSED", self._on_evaluation_dismissed),
            ("OPEN_FILE_BROWSER", self._on_open_file_browser),
            ("FILE_BROWSER_DISMISSED", self._on_file_browser_dismissed),
            ("LOAD_LOCAL_FILE", self._on_load_local_file),
            ("REQUEST_DELETE_DRAFT", self._on_request_delete_draft),
            ("CONFIRM_DELETE_DRAFT", self._on_confirm_delete_draft),
            ("CONFIRM_DELETE_DISMISSED", self._on_confirm_delete_dismissed),
            ("OPEN_SAVE_AS_DIALOG", self._on_open_save_as_dialog),
            ("SAVE_AS_DISMISSED", self._on_save_as_dismissed),
            ("CONFIRM_ABANDON_DISMISSED", self._on_confirm_abandon_dismissed),
            ("SPECIAL_JOB_ACCEPTED", self._on_special_job_accepted),
            ("SPECIAL_JOB_UPDATED", self._on_special_job_updated),
            ("SPECIAL_JOB_COMPLETED", self._on_special_job_updated),
            ("SAVE_SLOT_RESET", self._on_save_slot_reset),
            (SpecialJobUpdated, self._on_special_job_updated),
            (SpecialJobCompleted, self._on_special_job_updated),
            (SaveSlotReset, self._on_save_slot_reset),
        ]

        for event_key, handler in subscriptions:
            self.event_bus.subscribe(event_key, handler)

    def get_active_modals(self) -> List[Any]:
        """Returns currently open child modals ordered bottom-to-top for rendering."""
        candidates = [
            self.modal,
            self.file_browser_modal,
            self.save_as_modal,
            self.confirm_abandon_modal,
            self.confirm_delete_modal,
        ]
        return [m for m in candidates if m is not None]

    # ==========================================================================
    # SAVE HYDRATION & SPECIAL COMMISSION SYNC
    # ==========================================================================

    def hydrate_from_save(self) -> None:
        """Populates active regular contracts and special commissions from SaveManager."""
        if self.save_manager and hasattr(self.save_manager, "get_active_contracts"):
            saved_contracts = self.save_manager.get_active_contracts()
            if saved_contracts:
                if "EDITOR" in self.views:
                    self.views["EDITOR"].set_active_contracts(saved_contracts)
                if "JOB_BOARD" in self.views:
                    self.views["JOB_BOARD"].sync_queued_contracts(saved_contracts)

        self.sync_special_job_into_editor(focus_special=False)

    def set_editor_special_contract(
        self, contract: Optional[Dict[str, Any]], focus: bool = False
    ) -> None:
        """Sets or clears the dedicated Special Commission slot on EditorView."""
        editor = self.views.get("EDITOR")
        if editor is None:
            return

        if contract is not None:
            if hasattr(editor, "set_special_contract"):
                self._invoke_with_supported_kwargs(
                    editor.set_special_contract, contract, focus=focus
                )
            elif hasattr(editor, "contract_queue") and hasattr(
                editor.contract_queue, "set_special_contract"
            ):
                self._invoke_with_supported_kwargs(
                    editor.contract_queue.set_special_contract,
                    contract,
                    focus=focus,
                )
        else:
            if hasattr(editor, "clear_special_contract"):
                editor.clear_special_contract()
            elif hasattr(editor, "set_special_contract"):
                self._invoke_with_supported_kwargs(
                    editor.set_special_contract, None, focus=False
                )
            elif hasattr(editor, "contract_queue") and hasattr(
                editor.contract_queue, "clear_special_contract"
            ):
                editor.contract_queue.clear_special_contract()

    def sync_special_job_into_editor(self, focus_special: bool = False) -> None:
        """Syncs the player's currently ACCEPTED special job into EditorView."""
        if self.save_manager is None:
            return

        if self.special_job_catalog is None:
            self.special_job_catalog = SpecialJobCatalog(self.save_manager)

        active_job = self.special_job_catalog.get_active_special_job()
        if active_job is None:
            self.set_editor_special_contract(None, focus=False)
            return

        status, _ = self.special_job_catalog.get_job_status(active_job.id)
        if status == "ACCEPTED":
            self.set_editor_special_contract(
                active_job.to_contract_dict(), focus=focus_special
            )
        else:
            self.set_editor_special_contract(None, focus=False)

    def _on_special_job_accepted(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Hydrates a newly accepted NPC Special Commission into EditorView."""
        data = self._extract_payload(payload, kwargs)
        contract = data.get("contract")
        job_id = str(data.get("job_id") or "")

        if isinstance(contract, dict) and contract.get("is_special_job"):
            self.set_editor_special_contract(contract, focus=True)
            return

        if job_id and self.special_job_catalog is not None:
            job = self.special_job_catalog.get(job_id)
            if job is not None:
                self.set_editor_special_contract(job.to_contract_dict(), focus=True)
                return

        self.sync_special_job_into_editor(focus_special=True)

    def _on_special_job_updated(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Re-syncs EditorView's special commission slot when job state changes."""
        self.sync_special_job_into_editor(focus_special=False)

    def _on_save_slot_reset(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Clears active contracts and special commissions on save wipe."""
        self.set_editor_special_contract(None, focus=False)
        if "EDITOR" in self.views:
            self.views["EDITOR"].set_active_contracts([])
            self.views["EDITOR"].reset()
        if "JOB_BOARD" in self.views:
            self.views["JOB_BOARD"].sync_queued_contracts([])

    # ==========================================================================
    # CONTRACT & SUBMISSION HANDLERS
    # ==========================================================================

    def _on_request_contract_accept(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Checks the 3-slot contract cap before accepting a regular contract."""
        data = self._extract_payload(payload, kwargs)
        new_contract = data.get("contract")
        if not new_contract:
            return

        if new_contract.get("is_special_job"):
            self.set_editor_special_contract(new_contract, focus=True)
            self._on_switch_tab("EDITOR")
            return

        editor = self.views.get("EDITOR")
        active_contracts = getattr(editor, "active_contracts", []) if editor else []

        if len(active_contracts) >= 3:
            oldest_contract = active_contracts[0]
            self.confirm_abandon_modal = ConfirmAbandonModal(
                self.event_bus, oldest_contract, new_contract
            )
        else:
            self._on_contract_accepted(contract=new_contract)

    def _on_contract_accepted(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Enqueues an accepted contract into EditorView and switches to Editor."""
        data = self._extract_payload(payload, kwargs)
        contract = data.get("contract")
        abandon_oldest = data.get("abandon_oldest", False)

        if contract and "EDITOR" in self.views:
            editor = self.views["EDITOR"]
            if contract.get("is_special_job"):
                self.set_editor_special_contract(contract, focus=True)
            else:
                editor.add_contract(contract, abandon_oldest=abandon_oldest)
                if "JOB_BOARD" in self.views:
                    self.views["JOB_BOARD"].sync_queued_contracts(
                        editor.active_contracts
                    )
            self._on_switch_tab("EDITOR")

    def _on_submit_manuscript(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Captures submission metadata and opens EvaluationModal to grade the draft."""
        data = self._extract_payload(payload, kwargs)
        text = data.get("text", "")
        contract = data.get("contract", {})
        filename = data.get("filename", "untitled_draft")

        self.current_submitted_filename = filename
        self.current_submitted_text = text
        self.current_submitted_contract = contract

        self.modal = EvaluationModal(
            self.event_bus,
            text,
            contract,
            judge=self.judge,
            save_manager=self.save_manager,
        )

    def _mark_special_job_ready_in_save(
        self,
        job_id: str,
        payout: int,
        exp_reward: int,
        score: int,
        grade: str,
        word_count: int,
    ) -> None:
        """Persists READY_TO_TURN_IN status and pending rewards in SaveManager."""
        if not (self.save_manager and job_id):
            return

        extra_kwargs = {
            "payout": payout,
            "reward_payout": payout,
            "exp_reward": exp_reward,
            "score": score,
            "best_score": score,
            "grade": grade,
            "word_count": word_count,
            "title": self.current_submitted_filename,
            "content": self.current_submitted_text,
            "filename": self.current_submitted_filename,
        }

        for method_name in (
            "mark_special_job_ready_to_turn_in",
            "set_special_job_ready_to_turn_in",
            "mark_special_job_ready",
        ):
            fn = getattr(self.save_manager, method_name, None)
            if callable(fn):
                self._invoke_with_supported_kwargs(fn, job_id, **extra_kwargs)
                return

        update_fn = getattr(self.save_manager, "update_special_job_status", None)
        if callable(update_fn):
            self._invoke_with_supported_kwargs(
                update_fn, job_id, "READY_TO_TURN_IN", **extra_kwargs
            )

    def _on_evaluation_dismissed(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Processes grading outcome after EvaluationModal is dismissed."""
        data = self._extract_payload(payload, kwargs)
        payout = int(data.get("payout", 0) or 0)
        grade = str(data.get("grade", "")).strip().upper()

        if grade in GRADE_SCORES:
            score = GRADE_SCORES[grade]
        else:
            raw_score = data.get(
                "score", data.get("overall_score", data.get("final_score", 85))
            )
            score = (
                int(raw_score * 100)
                if isinstance(raw_score, float) and raw_score <= 1.0
                else int(raw_score)
            )

        contract = (
            self.current_submitted_contract
            if isinstance(self.current_submitted_contract, dict)
            else {}
        )
        is_special = bool(contract.get("is_special_job"))
        word_count = len(self.current_submitted_text.split())

        if is_special:
            if payout > 0:
                job_id = str(
                    contract.get("special_job_id") or contract.get("id") or ""
                )
                npc_id = str(contract.get("npc_id") or "")
                npc_name = str(
                    contract.get("npc_name")
                    or contract.get("publisher")
                    or "Client"
                )
                exp_reward = int(contract.get("exp_reward", 0) or 0)

                self._mark_special_job_ready_in_save(
                    job_id=job_id,
                    payout=payout,
                    exp_reward=exp_reward,
                    score=score,
                    grade=grade,
                    word_count=word_count,
                )

                if self.event_bus and hasattr(self.event_bus, "emit"):
                    self.event_bus.emit(
                        "SPECIAL_JOB_READY_TO_TURN_IN",
                        job_id=job_id,
                        npc_id=npc_id,
                        npc_name=npc_name,
                        filename=self.current_submitted_filename,
                        content=self.current_submitted_text,
                        payout=payout,
                        score=score,
                        grade=grade,
                        word_count=word_count,
                    )
                    self.event_bus.emit(
                        SpecialJobUpdated(job_id=job_id, status="READY_TO_TURN_IN")
                    )

                if "EDITOR" in self.views:
                    editor = self.views["EDITOR"]
                    self.set_editor_special_contract(None, focus=False)
                    if hasattr(editor, "remove_completed_contract"):
                        editor.remove_completed_contract(contract)
                    if hasattr(editor, "reset"):
                        editor.reset()
                    if hasattr(editor, "set_status_message"):
                        editor.set_status_message(
                            f"Approved! Speak to {npc_name} to collect ${payout}."
                        )

                self._on_switch_tab("JOB_BOARD")
        else:
            if payout > 0 and self.current_submitted_filename:
                publisher = contract.get("publisher", "Pulp")
                raw_genre = str(contract.get("genre", "General"))
                genre = raw_genre.split("/")[0].strip()
                subgenre = contract.get("subgenre", "")

                if self.event_bus and hasattr(self.event_bus, "emit"):
                    self.event_bus.emit(
                        "SUBMISSION_APPROVED",
                        filename=self.current_submitted_filename,
                        publisher=publisher,
                        genre=genre,
                        subgenre=subgenre,
                        content=self.current_submitted_text,
                        payout=payout,
                        score=score,
                        word_count=word_count,
                    )

            if "EDITOR" in self.views and contract:
                self.views["EDITOR"].remove_completed_contract(contract)
                self.views["EDITOR"].reset()

            self._on_switch_tab("JOB_BOARD")

        self.modal = None
        self.current_submitted_filename = ""
        self.current_submitted_text = ""
        self.current_submitted_contract = None

    # ==========================================================================
    # FILE BROWSER & CHILD MODAL HANDLERS
    # ==========================================================================

    def _on_open_file_browser(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Opens FileBrowserModal for in-progress local drafts."""
        self.file_browser_modal = FileBrowserModal(
            self.event_bus, self.file_io_manager, is_portfolio=False
        )

    def _on_file_browser_dismissed(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Closes FileBrowserModal and any stacked delete confirmation dialog."""
        self.file_browser_modal = None
        self.confirm_delete_modal = None

    def _on_load_local_file(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Loads selected local manuscript text and optional contract into EditorView."""
        data = self._extract_payload(payload, kwargs)
        content = data.get("content", "")
        filename = data.get("filename", "")
        contract = data.get("contract", None)

        if "EDITOR" in self.views:
            editor = self.views["EDITOR"]
            if hasattr(editor, "reset"):
                editor.reset(text=content, contract=contract)
            elif hasattr(editor, "editor_text"):
                editor.editor_text = content
                if contract:
                    editor.add_contract(contract)

            if filename:
                editor.current_filename = filename.replace(".txt", "")

    def _on_request_delete_draft(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Opens ConfirmDeleteModal on top of FileBrowserModal for filename."""
        data = self._extract_payload(payload, kwargs)
        filename = data.get("filename", "")
        if filename:
            self.confirm_delete_modal = ConfirmDeleteModal(self.event_bus, filename)

    def _on_confirm_delete_draft(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Deletes the confirmed draft and its sidecar from disk and refreshes browser."""
        data = self._extract_payload(payload, kwargs)
        filename = data.get("filename", "")
        if not filename:
            return

        self.file_io_manager.delete_draft(filename)

        editor = self.views.get("EDITOR")
        deleted_stem = filename.replace(".txt", "")
        if editor and getattr(editor, "current_filename", "") == deleted_stem:
            editor.current_filename = "untitled_draft"

        if self.file_browser_modal is not None:
            self.file_browser_modal.refresh_files()

    def _on_confirm_delete_dismissed(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Closes ConfirmDeleteModal while keeping FileBrowserModal open."""
        self.confirm_delete_modal = None

    def _on_open_save_as_dialog(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Opens SaveAsModal configured for SAVE, SUBMIT, or NEW workflow."""
        data = self._extract_payload(payload, kwargs)
        current_filename = data.get("current_filename", "untitled_draft")
        existing_tags: List[str] = []
        if current_filename and current_filename != "untitled_draft":
            meta = self.file_io_manager.get_file_metadata(
                current_filename, is_portfolio=False
            )
            existing_tags = list(meta.get("tags", []))

        self.save_as_modal = SaveAsModal(
            self.event_bus,
            current_filename=current_filename,
            text_content=data.get("text_content", ""),
            contract=data.get("contract", None),
            mode=data.get("mode", "SAVE"),
            initial_tags=existing_tags,
        )

    def _on_save_as_dismissed(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Closes SaveAsModal."""
        self.save_as_modal = None

    def _on_confirm_abandon_dismissed(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Closes ConfirmAbandonModal."""
        self.confirm_abandon_modal = None