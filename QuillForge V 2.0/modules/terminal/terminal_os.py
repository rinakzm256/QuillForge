"""Top-level CRT terminal tab orchestrator and modal router for QuillForge.

Single Responsibility:
    Manages the 320x180 CRT virtual canvas, switches between the three primary
    terminal tabs (`JOB_BOARD`, `EDITOR`, `ACHIEVEMENTS`), coordinates modal
    overlays (`EvaluationModal`, `FileBrowserModal`, `SaveAsModal`,
    `ConfirmAbandonModal`, `ConfirmDeleteModal`), routes input events, and
    executes the two-pass rendering pipeline (pixel-art background pass + 1:1
    native typography pass).

Architecture & Coupling:
    - Instantiated and driven by the main game/scene controller.
    - Delegates view rendering and input to ``modules.terminal.views``.
    - Delegates blocking overlay dialogs to ``modules.terminal.modals``.
    - Shares ``ProjectCatalog``, ``SpecialJobCatalog``, and ``SimulatedJudge``
      services bound to ``SaveManager`` so community project perks and NPC
      special commissions propagate cleanly across views and modals.
    - EventBus Subscriptions:
        * ``REQUEST_CONTRACT_ACCEPT``
        * ``CONTRACT_ACCEPTED``
        * ``SUBMIT_MANUSCRIPT``
        * ``EVALUATION_DISMISSED``
        * ``OPEN_FILE_BROWSER``
        * ``FILE_BROWSER_DISMISSED``
        * ``LOAD_LOCAL_FILE``
        * ``REQUEST_DELETE_DRAFT``
        * ``CONFIRM_DELETE_DRAFT``
        * ``CONFIRM_DELETE_DISMISSED``
        * ``OPEN_SAVE_AS_DIALOG``
        * ``SAVE_AS_DISMISSED``
        * ``CONFIRM_ABANDON_DISMISSED``
        * ``SPECIAL_JOB_ACCEPTED``
        * ``SPECIAL_JOB_UPDATED``
        * ``SPECIAL_JOB_COMPLETED``
        * ``SAVE_SLOT_RESET``
    - EventBus Emissions:
        * ``SUBMISSION_APPROVED`` (when a regular contract passes with payout > 0)
        * ``SPECIAL_JOB_READY_TO_TURN_IN`` (when a special commission passes with payout > 0)
        * ``SPECIAL_JOB_UPDATED`` (when special commission state changes)
"""

from __future__ import annotations

import inspect
import os
from typing import Any, Callable, Dict, List, Optional, Tuple

import pygame

from data.file_io_manager import FileIOManager
from modules.projects import ProjectCatalog
from modules.simulated_judge import SimulatedJudge
from modules.special_jobs import SpecialJobCatalog

from .core import VIRTUAL_HEIGHT, VIRTUAL_WIDTH
from .modals import (
    ConfirmAbandonModal,
    ConfirmDeleteModal,
    EvaluationModal,
    FileBrowserModal,
    SaveAsModal,
)
from .views import AchievementsView, EditorView, JobBoardView

__all__ = ["TerminalOS", "GRADE_SCORES", "TAB_REGIONS"]

# Grade string to numeric score mapping table
GRADE_SCORES: Dict[str, int] = {
    "S": 95,
    "A": 85,
    "B": 75,
    "C": 65,
    "D": 55,
}

# Declarative tab hitbox regions in native (320x180) CRT header space: (tab_key, min_x, max_x)
TAB_REGIONS: List[Tuple[str, int, int]] = [
    ("JOB_BOARD", 44, 104),
    ("EDITOR", 105, 176),
    ("ACHIEVEMENTS", 177, 264),
]

TAB_BAR_Y_MIN: int = 22
TAB_BAR_Y_MAX: int = 44


class TerminalOS:
    """Top-level tab orchestrator blitting 320x180 pixel-art backgrounds and
    projecting high-resolution UI typography overlays onto the target display.

    Attributes:
        event_bus (Optional[Any]): Central pub/sub event bus.
        save_manager (Optional[Any]): Persistence service for active contracts and progress.
        project_catalog (Optional[ProjectCatalog]): Shared community project catalog and perk service.
        special_job_catalog (Optional[SpecialJobCatalog]): Shared NPC special commission catalog.
        judge (SimulatedJudge): Manuscript evaluation engine wired with live town perks.
        width (int): Fixed virtual canvas width (`320`).
        height (int): Fixed virtual canvas height (`180`).
        surface (pygame.Surface): Native 320x180 virtual surface for pixel-art backgrounds.
        native_surface (pygame.Surface): Alias to `self.surface` for viewport compatibility.
        file_io_manager (FileIOManager): Local manuscript and contract sidecar I/O manager.
        tab_backgrounds (Dict[str, Optional[pygame.Surface]]): Pre-baked 320x180 tab PNGs.
        views (Dict[str, Any]): Active tab view instances keyed by tab identifier.
        active_tab (str): Currently focused tab key (`"JOB_BOARD"`, `"EDITOR"`, `"ACHIEVEMENTS"`).
        modal (Optional[EvaluationModal]): Active manuscript evaluation summary modal.
        file_browser_modal (Optional[FileBrowserModal]): Active local file browser modal.
        save_as_modal (Optional[SaveAsModal]): Active save/submit/new filename prompt modal.
        confirm_abandon_modal (Optional[ConfirmAbandonModal]): Active 3/3 queue warning modal.
        confirm_delete_modal (Optional[ConfirmDeleteModal]): Active draft delete confirmation modal.
    """

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        width: int = VIRTUAL_WIDTH,
        height: int = VIRTUAL_HEIGHT,
    ) -> None:
        self.event_bus = event_bus
        self.save_manager = save_manager
        self.width: int = VIRTUAL_WIDTH
        self.height: int = VIRTUAL_HEIGHT

        # Shared community project catalog, special job catalog, and perk-aware judge
        self.project_catalog: Optional[ProjectCatalog] = (
            ProjectCatalog(save_manager) if save_manager is not None else None
        )
        self.special_job_catalog: Optional[SpecialJobCatalog] = (
            SpecialJobCatalog(save_manager) if save_manager is not None else None
        )
        self.judge: SimulatedJudge = SimulatedJudge(
            save_manager, self.project_catalog
        )

        # Native virtual surface (320x180) for pixel-art CRT backgrounds
        self.surface = pygame.Surface((self.width, self.height))
        self.native_surface = self.surface

        # Low-level File Manager for browser and save ops
        self.file_io_manager = FileIOManager(self.event_bus)

        # Native 320x180 tab backgrounds (CRT bezel and active tab underline baked in)
        self.tab_backgrounds: Dict[str, Optional[pygame.Surface]] = {
            "JOB_BOARD": self._load_asset("job_view.png"),
            "EDITOR": self._load_asset("editor_view.png"),
            "ACHIEVEMENTS": self._load_asset("community_view.png"),
        }

        # Sub-views
        self.views: Dict[str, Any] = {
            "JOB_BOARD": JobBoardView(
                event_bus, save_manager, self.project_catalog
            ),
            "EDITOR": EditorView(event_bus),
            "ACHIEVEMENTS": AchievementsView(event_bus, save_manager),
        }

        self.active_tab: str = "JOB_BOARD"

        # Modals Overlay State (ordered bottom-to-top for layered rendering)
        self.modal: Optional[EvaluationModal] = None
        self.file_browser_modal: Optional[FileBrowserModal] = None
        self.save_as_modal: Optional[SaveAsModal] = None
        self.confirm_abandon_modal: Optional[ConfirmAbandonModal] = None
        self.confirm_delete_modal: Optional[ConfirmDeleteModal] = None

        # Active Submission Context
        self.current_submitted_filename: str = ""
        self.current_submitted_text: str = ""
        self.current_submitted_contract: Optional[Dict[str, Any]] = None

        # Hydrate active regular contracts from SaveManager into EditorView and JobBoardView
        if self.save_manager and hasattr(self.save_manager, "get_active_contracts"):
            saved_contracts = self.save_manager.get_active_contracts()
            if saved_contracts:
                if "EDITOR" in self.views:
                    self.views["EDITOR"].set_active_contracts(saved_contracts)
                if "JOB_BOARD" in self.views:
                    self.views["JOB_BOARD"].sync_queued_contracts(saved_contracts)

        # Hydrate active NPC special commission into EditorView's dedicated slot
        self._sync_special_job_into_editor(focus_special=False)

        self._register_event_subscriptions()

    @staticmethod
    def _extract_payload(
        payload: Optional[Dict[str, Any]], kwargs: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Normalizes EventBus handler arguments supporting dict payloads or kwargs."""
        return payload if isinstance(payload, dict) else kwargs

    @staticmethod
    def _invoke_with_supported_kwargs(
        func: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> Any:
        """Calls ``func(*args, **filtered_kwargs)`` passing only accepted keyword args."""
        try:
            sig = inspect.signature(func)
            accepts_var_kw = any(
                p.kind == inspect.Parameter.VAR_KEYWORD
                for p in sig.parameters.values()
            )
            if accepts_var_kw:
                return func(*args, **kwargs)
            filtered = {
                k: v for k, v in kwargs.items() if k in sig.parameters
            }
            return func(*args, **filtered)
        except (TypeError, ValueError):
            return func(*args)

    def _register_event_subscriptions(self) -> None:
        """Registers all EventBus subscriptions."""
        if not (self.event_bus and hasattr(self.event_bus, "subscribe")):
            return

        subscriptions = [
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
        ]

        for event_name, handler in subscriptions:
            self.event_bus.subscribe(event_name, handler)

    def _load_asset(self, filename: str) -> Optional[pygame.Surface]:
        """Locates and loads native 320x180 UI graphics with alpha conversion."""
        base_dir = os.path.dirname(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        )
        search_paths = [
            os.path.join(base_dir, "assets", "ui", "overlays", filename),
            os.path.join(base_dir, "assets", "ui", "elements", filename),
            os.path.join(base_dir, "assets", "ui", filename),
            os.path.join(base_dir, "assets", "images", filename),
            os.path.join(base_dir, "assets", filename),
            os.path.join(base_dir, filename),
        ]

        for path in search_paths:
            if os.path.exists(path):
                try:
                    img = pygame.image.load(path).convert_alpha()
                    if img.get_size() != (self.width, self.height):
                        return pygame.transform.scale(img, (self.width, self.height))
                    return img
                except Exception as exc:
                    print(f"[TerminalOS Warning] Could not load asset {path}: {exc}")
        return None

    def _get_active_modals(self) -> List[Any]:
        """Returns ordered list of currently open modal overlays (bottom-to-top draw order)."""
        candidates = [
            self.modal,
            self.file_browser_modal,
            self.save_as_modal,
            self.confirm_abandon_modal,
            self.confirm_delete_modal,
        ]
        return [m for m in candidates if m is not None]

    # ==========================================================================
    # SPECIAL COMMISSION HYDRATION & SYNC HELPERS
    # ==========================================================================

    def _set_editor_special_contract(
        self, contract: Optional[Dict[str, Any]], focus: bool = False
    ) -> None:
        """Sets or clears the dedicated Special Commission slot on `EditorView`."""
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

    def _sync_special_job_into_editor(self, focus_special: bool = False) -> None:
        """Syncs the player's currently ACCEPTED special job from `SaveManager` into `EditorView`."""
        if self.save_manager is None:
            return

        if self.special_job_catalog is None:
            self.special_job_catalog = SpecialJobCatalog(self.save_manager)

        active_job = self.special_job_catalog.get_active_special_job()
        if active_job is None:
            self._set_editor_special_contract(None, focus=False)
            return

        status, _ = self.special_job_catalog.get_job_status(active_job.id)
        if status == "ACCEPTED":
            self._set_editor_special_contract(
                active_job.to_contract_dict(), focus=focus_special
            )
        else:
            # READY_TO_TURN_IN or COMPLETED jobs are locked from further terminal submission
            self._set_editor_special_contract(None, focus=False)

    def _on_special_job_accepted(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Hydrates a newly accepted NPC Special Commission into `EditorView`."""
        data = self._extract_payload(payload, kwargs)
        contract = data.get("contract")
        job_id = str(data.get("job_id") or "")

        if isinstance(contract, dict) and contract.get("is_special_job"):
            self._set_editor_special_contract(contract, focus=True)
            return

        if job_id and self.special_job_catalog is not None:
            job = self.special_job_catalog.get(job_id)
            if job is not None:
                self._set_editor_special_contract(
                    job.to_contract_dict(), focus=True
                )
                return

        self._sync_special_job_into_editor(focus_special=True)

    def _on_special_job_updated(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Re-syncs `EditorView`'s dedicated special commission slot when job state changes."""
        self._sync_special_job_into_editor(focus_special=False)

    def _on_save_slot_reset(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Clears active contracts and special commissions from terminal views on save wipe."""
        self._set_editor_special_contract(None, focus=False)
        if "EDITOR" in self.views:
            self.views["EDITOR"].set_active_contracts([])
            self.views["EDITOR"].reset()
        if "JOB_BOARD" in self.views:
            self.views["JOB_BOARD"].sync_queued_contracts([])

    # ==========================================================================
    # CONTRACT & SUBMISSION HANDLERS
    # ==========================================================================

    def _on_request_contract_accept(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Checks active contract capacity (max 3) before accepting a regular contract."""
        data = self._extract_payload(payload, kwargs)
        new_contract = data.get("contract")
        if not new_contract:
            return

        if new_contract.get("is_special_job"):
            self._set_editor_special_contract(new_contract, focus=True)
            self.active_tab = "EDITOR"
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
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Adds an accepted contract into `EditorView`, syncs `JobBoardView`, and focuses Editor."""
        data = self._extract_payload(payload, kwargs)
        contract = data.get("contract")
        abandon_oldest = data.get("abandon_oldest", False)

        if contract and "EDITOR" in self.views:
            editor = self.views["EDITOR"]
            if contract.get("is_special_job"):
                self._set_editor_special_contract(contract, focus=True)
            else:
                editor.add_contract(contract, abandon_oldest=abandon_oldest)
                if "JOB_BOARD" in self.views:
                    self.views["JOB_BOARD"].sync_queued_contracts(
                        editor.active_contracts
                    )
            self.active_tab = "EDITOR"

    def _on_submit_manuscript(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Captures submission metadata and opens `EvaluationModal` to grade the draft."""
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
        score: int,
        word_count: int,
    ) -> None:
        """Persists READY_TO_TURN_IN status and evaluated reward metadata in `SaveManager`."""
        if not (self.save_manager and job_id):
            return

        extra_kwargs = {
            "payout": payout,
            "reward_payout": payout,
            "score": score,
            "best_score": score,
            "word_count": word_count,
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
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles evaluation dismissal for regular contracts and NPC special commissions."""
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

                self._mark_special_job_ready_in_save(
                    job_id=job_id,
                    payout=payout,
                    score=score,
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
                        "SPECIAL_JOB_UPDATED",
                        job_id=job_id,
                        status="READY_TO_TURN_IN",
                    )

                if "EDITOR" in self.views:
                    editor = self.views["EDITOR"]
                    self._set_editor_special_contract(None, focus=False)
                    if hasattr(editor, "remove_completed_contract"):
                        editor.remove_completed_contract(contract)
                    if hasattr(editor, "reset"):
                        editor.reset()
                    if hasattr(editor, "set_status_message"):
                        editor.set_status_message(
                            f"Approved! Speak to {npc_name} to collect ${payout}."
                        )

                self.active_tab = "JOB_BOARD"
            # If rejected (payout <= 0), leave the special job in EditorView so player can revise.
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

            self.active_tab = "JOB_BOARD"

        self.modal = None
        self.current_submitted_filename = ""
        self.current_submitted_text = ""
        self.current_submitted_contract = None

    # ==========================================================================
    # FILE BROWSER & MODAL HANDLERS
    # ==========================================================================

    def _on_open_file_browser(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Opens `FileBrowserModal` for in-progress local drafts."""
        self.file_browser_modal = FileBrowserModal(
            self.event_bus, self.file_io_manager, is_portfolio=False
        )

    def _on_file_browser_dismissed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Closes `FileBrowserModal` (and any stacked delete confirmation dialog)."""
        self.file_browser_modal = None
        self.confirm_delete_modal = None

    def _on_load_local_file(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Loads selected local manuscript text and optional contract into `EditorView`."""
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
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Opens `ConfirmDeleteModal` on top of `FileBrowserModal` for `filename`."""
        data = self._extract_payload(payload, kwargs)
        filename = data.get("filename", "")
        if filename:
            self.confirm_delete_modal = ConfirmDeleteModal(self.event_bus, filename)

    def _on_confirm_delete_draft(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Deletes the confirmed draft and its sidecar from disk and refreshes the browser."""
        data = self._extract_payload(payload, kwargs)
        filename = data.get("filename", "")
        if not filename:
            return

        self.file_io_manager.delete_draft(filename)

        # If the deleted file was currently named in the editor, reset its filename stem
        # so background autosaves do not silently recreate the deleted file.
        editor = self.views.get("EDITOR")
        deleted_stem = filename.replace(".txt", "")
        if editor and getattr(editor, "current_filename", "") == deleted_stem:
            editor.current_filename = "untitled_draft"

        if self.file_browser_modal is not None:
            self.file_browser_modal.refresh_files()

    def _on_confirm_delete_dismissed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Closes `ConfirmDeleteModal` while keeping `FileBrowserModal` open."""
        self.confirm_delete_modal = None

    def _on_open_save_as_dialog(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Opens `SaveAsModal` configured for `"SAVE"`, `"SUBMIT"`, or `"NEW"` workflow."""
        data = self._extract_payload(payload, kwargs)
        self.save_as_modal = SaveAsModal(
            self.event_bus,
            current_filename=data.get("current_filename", "untitled_draft"),
            text_content=data.get("text_content", ""),
            contract=data.get("contract", None),
            mode=data.get("mode", "SAVE"),
        )

    def _on_save_as_dismissed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Closes `SaveAsModal`."""
        self.save_as_modal = None

    def _on_confirm_abandon_dismissed(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Closes `ConfirmAbandonModal`."""
        self.confirm_abandon_modal = None

    # ==========================================================================
    # EVENT PROCESSING, UPDATE & DUAL-PASS RENDERING
    # ==========================================================================

    def process_event(
        self,
        event: pygame.event.Event,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> bool:
        """Routes input events to the top-most active modal first, then tabs, then active view."""
        # 1. Top-most active modal intercepts input first
        for active_modal in reversed(self._get_active_modals()):
            if hasattr(active_modal, "process_event"):
                return bool(active_modal.process_event(event, virtual_mouse_pos))

        # 2. Tab Navigation Hitbox Testing (1.Jobs / 2.Editor / 3.Community)
        if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            mx, my = virtual_mouse_pos
            if TAB_BAR_Y_MIN <= my <= TAB_BAR_Y_MAX:
                for tab_key, min_x, max_x in TAB_REGIONS:
                    if min_x <= mx <= max_x:
                        self.active_tab = tab_key
                        return True

        # 3. Route to active tab view
        current_view = self.views.get(self.active_tab)
        if current_view and hasattr(current_view, "process_event"):
            return bool(current_view.process_event(event, virtual_mouse_pos))

        return False

    def update(self, dt: float) -> None:
        """Forwards frame delta-time ticks to the currently active terminal tab view."""
        current_view = self.views.get(self.active_tab)
        if current_view and hasattr(current_view, "update"):
            current_view.update(dt)

    def _render_modal(
        self,
        modal_obj: Any,
        surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int],
    ) -> None:
        """Blits a standalone 320x180 fallback modal surface onto `surface`."""
        if not (modal_obj and hasattr(modal_obj, "render")):
            return

        res = modal_obj.render(virtual_mouse_pos)
        if isinstance(res, pygame.Surface):
            surface.blit(res, (0, 0))

    def render(
        self,
        surface: Optional[pygame.Surface] = None,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
        **kwargs: Any,
    ) -> pygame.Surface:
        """Pass 1: Blits crisp 320x180 pixel-art background onto virtual surface."""
        target_surf = surface if surface is not None else self.surface

        active_bg = self.tab_backgrounds.get(self.active_tab)
        if active_bg:
            target_surf.blit(active_bg, (0, 0))
        else:
            target_surf.fill((253, 251, 247))

        # Fallback rendering for any sub-view not supporting render_high_res
        current_view = self.views.get(self.active_tab)
        if current_view and not hasattr(current_view, "render_high_res"):
            if hasattr(current_view, "render"):
                current_view.render(target_surf, virtual_mouse_pos)

        # Fallback rendering for any modal not supporting render_high_res
        for active_modal in self._get_active_modals():
            if not hasattr(active_modal, "render_high_res"):
                self._render_modal(active_modal, target_surf, virtual_mouse_pos)

        return target_surf

    def render_high_res_overlay(
        self,
        screen_surface: pygame.Surface,
        virtual_mouse_pos: Tuple[int, int] = (0, 0),
    ) -> None:
        """Pass 2: Projects 320x180 UI layouts onto native monitor resolution for 1:1 text clarity."""
        sw, sh = screen_surface.get_size()
        scale = min(sw / self.width, sh / self.height)
        scaled_w = int(self.width * scale)
        scaled_h = int(self.height * scale)
        dest_x = (sw - scaled_w) // 2
        dest_y = (sh - scaled_h) // 2
        offset = (dest_x, dest_y)

        current_view = self.views.get(self.active_tab)
        if current_view and hasattr(current_view, "render_high_res"):
            current_view.render_high_res(
                screen_surface, virtual_mouse_pos, scale, offset
            )

        for active_modal in self._get_active_modals():
            if hasattr(active_modal, "render_high_res"):
                active_modal.render_high_res(
                    screen_surface, virtual_mouse_pos, scale, offset
                )