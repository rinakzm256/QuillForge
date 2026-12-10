"""Filesystem persistence manager for manuscript drafts, sidecars, and published works.

Single Responsibility:
    Manages low-level disk reading, writing, deletion, migration, and directory listing
    for player-authored ``.txt`` manuscripts and companion ``.meta.json`` contract
    sidecars across ``data/in_progress/`` and ``data/portfolio/``.

Architecture & Coupling:
    - Decoupled disk I/O service initialized at startup and queried directly by
      UI views/modals (``EditorView``, ``FileBrowserModal``, ``SaveAsModal``) for
      synchronous file loads, deletions, and directory listings.
    - Reacts asynchronously to ``EventBus`` lifecycle events so editor and
      evaluation flows never touch ``os`` or ``shutil`` directly.
    - EventBus Subscriptions:
        * ``AUTOSAVE_TRIGGERED`` -> persists active editor text and attached
          contract metadata to ``data/in_progress/``.
        * ``SUBMISSION_APPROVED`` -> promotes an accepted manuscript into
          ``data/portfolio/`` tagged with the publisher's name.
        * ``CLEAR_PORTFOLIO_FILES`` -> deletes all ``.txt`` files inside
          ``data/portfolio/``.
    - EventBus Emissions: None.

Dependencies:
    - Standard library: ``json``, ``os``, ``shutil``, ``typing``
"""

import json
import os
import shutil
from typing import Any, Dict, List, Optional, Tuple


class FileIOManager:
    """Handles low-level file reading, writing, and directory management for drafts, metadata sidecars, and published works.

    Attributes:
        event_bus (Any): Central pub/sub broker used to subscribe to autosave,
            publication, and cleanup events.
        base_dir (str): Resolved project root directory path.
        in_progress_dir (str): Directory storing active drafts and ``.meta.json``
            contract sidecars (``data/in_progress``).
        portfolio_dir (str): Directory storing published ``.txt`` manuscripts
            (``data/portfolio``).
    """

    # ==========================================================================
    # INITIALIZATION & EVENTBUS WIRING
    # ==========================================================================

    def __init__(self, event_bus: Any) -> None:
        """Initializes storage directories and registers EventBus lifecycle listeners.

        Args:
            event_bus: Central ``EventBus`` instance (or ``None`` in standalone tests).
        """
        self.event_bus = event_bus

        # Traverse up two levels (data/file_io_manager.py -> data/ -> project root)
        self.base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.in_progress_dir = os.path.join(self.base_dir, "data", "in_progress")
        self.portfolio_dir = os.path.join(self.base_dir, "data", "portfolio")

        os.makedirs(self.in_progress_dir, exist_ok=True)
        os.makedirs(self.portfolio_dir, exist_ok=True)

        self._register_events()

    def _register_events(self) -> None:
        """Subscribes disk persistence handlers to domain events on ``event_bus``."""
        if self.event_bus and hasattr(self.event_bus, "subscribe"):
            self.event_bus.subscribe("AUTOSAVE_TRIGGERED", self.handle_autosave)
            self.event_bus.subscribe("SUBMISSION_APPROVED", self.handle_publication)
            self.event_bus.subscribe(
                "CLEAR_PORTFOLIO_FILES", self.handle_clear_portfolio_files
            )

    # ==========================================================================
    # DISK READ / WRITE & DIRECTORY OPERATIONS
    # ==========================================================================

    def write_draft(
        self,
        filename: str,
        content: str,
        contract: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Writes a manuscript ``.txt`` file and an optional companion ``.meta.json`` sidecar.

        If ``contract`` is omitted or ``None`` (e.g., saving a free-write draft over
        a filename that previously held a contract draft), any existing ``.meta.json``
        sidecar is removed so stale contract requirements do not re-attach on reload.

        Args:
            filename: Target draft filename (with or without ``.txt`` extension).
            content: Full UTF-8 manuscript text body to write.
            contract: Optional active contract dictionary serialized alongside the draft.
        """
        # Strip .txt if caller included it to prevent double extensions (e.g., draft.txt.txt)
        safe_base = os.path.basename(filename).replace(".txt", "")
        txt_path = os.path.join(self.in_progress_dir, f"{safe_base}.txt")
        meta_path = os.path.join(self.in_progress_dir, f"{safe_base}.meta.json")

        # 1. Write text manuscript
        with open(txt_path, "w", encoding="utf-8") as f:
            f.write(content)

        # 2. Persist or clean up companion contract sidecar metadata
        if contract and isinstance(contract, dict):
            with open(meta_path, "w", encoding="utf-8") as f:
                json.dump(contract, f, indent=2)
        elif os.path.exists(meta_path):
            os.remove(meta_path)

    def read_file(
        self, filename: str, is_portfolio: bool = False
    ) -> Tuple[str, Optional[Dict[str, Any]]]:
        """Reads a ``.txt`` manuscript and its optional contract sidecar from disk.

        Args:
            filename: Manuscript filename (with or without ``.txt`` extension).
            is_portfolio: If ``True``, reads from ``data/portfolio/`` and skips
                sidecar lookup; otherwise reads from ``data/in_progress/``.

        Returns:
            A 2-tuple ``(content, contract_dict)`` where ``content`` is the file
            text (or ``""`` if missing) and ``contract_dict`` is the parsed JSON
            sidecar dictionary (or ``None`` if absent/unreadable).
        """
        directory = self.portfolio_dir if is_portfolio else self.in_progress_dir
        safe_base = os.path.basename(filename).replace(".txt", "")
        txt_path = os.path.join(directory, f"{safe_base}.txt")
        meta_path = os.path.join(directory, f"{safe_base}.meta.json")

        content = ""
        contract = None

        if os.path.exists(txt_path):
            with open(txt_path, "r", encoding="utf-8") as f:
                content = f.read()

        if not is_portfolio and os.path.exists(meta_path):
            try:
                with open(meta_path, "r", encoding="utf-8") as f:
                    contract = json.load(f)
            except Exception as e:
                print(
                    f"[FileIOManager Warning] Failed to load metadata sidecar for {filename}: {e}"
                )

        return content, contract

    def delete_draft(self, filename: str) -> bool:
        """Permanently deletes an in-progress manuscript and all associated sidecar files.

        Removes ``<basename>.txt``, ``<basename>.meta.json``, and any legacy
        ``<basename>.json`` metadata file inside ``data/in_progress/``.

        Args:
            filename: Target in-progress filename (with or without ``.txt`` extension).

        Returns:
            ``True`` if at least one matching file was removed from disk,
            ``False`` if no matching files existed or deletion failed.
        """
        safe_base = os.path.basename(filename).replace(".txt", "")
        if not safe_base:
            return False

        candidate_paths = [
            os.path.join(self.in_progress_dir, f"{safe_base}.txt"),
            os.path.join(self.in_progress_dir, f"{safe_base}.meta.json"),
            os.path.join(self.in_progress_dir, f"{safe_base}.json"),
        ]

        deleted_any = False
        for path in candidate_paths:
            if os.path.exists(path):
                try:
                    os.remove(path)
                    deleted_any = True
                except Exception as e:
                    print(
                        f"[FileIOManager Warning] Failed to delete {os.path.basename(path)}: {e}"
                    )

        return deleted_any

    def move_to_portfolio(
        self, filename: str, publisher: str, content: str = ""
    ) -> bool:
        """Promotes an approved draft to ``data/portfolio/``, tagged with the publisher name.

        Deletes the draft's ``.meta.json`` sidecar upon publication. If the draft
        was never saved to ``data/in_progress/`` prior to submission (e.g., written
        and submitted in a single session), falls back to writing ``content``
        directly to the destination portfolio path.

        Args:
            filename: Source manuscript filename (with or without ``.txt`` extension).
            publisher: Publisher or client name embedded in the archived filename
                as ``<basename>_[<publisher>].txt``.
            content: Fallback manuscript text used if no draft file exists on disk.

        Returns:
            ``True`` if the manuscript was moved or written to the portfolio,
            ``False`` if neither a source draft file nor fallback content existed.
        """
        safe_base = os.path.basename(filename).replace(".txt", "")
        src_txt = os.path.join(self.in_progress_dir, f"{safe_base}.txt")
        src_meta = os.path.join(self.in_progress_dir, f"{safe_base}.meta.json")

        dest_name = f"{safe_base}_[{publisher}].txt"
        dest_txt = os.path.join(self.portfolio_dir, dest_name)

        # Remove draft sidecar upon publication so it does not linger in in_progress
        if os.path.exists(src_meta):
            try:
                os.remove(src_meta)
            except Exception:
                pass

        if os.path.exists(src_txt):
            shutil.move(src_txt, dest_txt)
            return True
        elif content:
            # Handle immediate submissions where the player never manually saved a draft
            with open(dest_txt, "w", encoding="utf-8") as f:
                f.write(content)
            return True

        return False

    def get_file_list(self, is_portfolio: bool = False) -> List[str]:
        """Lists all ``.txt`` manuscript filenames in either drafts or portfolio storage.

        Args:
            is_portfolio: If ``True``, scans ``data/portfolio/``; otherwise scans
                ``data/in_progress/``.

        Returns:
            Sorted list of ``.txt`` filenames (excluding ``.meta.json`` sidecars), or an
            empty list if the directory does not exist.
        """
        directory = self.portfolio_dir if is_portfolio else self.in_progress_dir
        if os.path.exists(directory):
            return sorted(
                f for f in os.listdir(directory) if f.endswith(".txt")
            )
        return []

    # ==========================================================================
    # EVENTBUS SUBSCRIBER HANDLERS (**kwargs COMPLIANT)
    # ==========================================================================

    def handle_autosave(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``AUTOSAVE_TRIGGERED`` by persisting the current draft and contract.

        Args:
            payload: Optional positional dictionary payload.
            **kwargs: Unpacked EventBus fields (``filename``, ``content``, ``contract``).
        """
        data = payload if isinstance(payload, dict) else kwargs
        filename = data.get("filename")
        content = data.get("content")
        contract = data.get("contract")
        if filename and content is not None:
            self.write_draft(filename, content, contract=contract)

    def handle_publication(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``SUBMISSION_APPROVED`` by archiving the accepted manuscript to portfolio.

        Args:
            payload: Optional positional dictionary payload.
            **kwargs: Unpacked EventBus fields (``filename``, ``publisher``, ``content``).
        """
        data = payload if isinstance(payload, dict) else kwargs
        filename = data.get("filename")
        publisher = data.get("publisher", "Pulp")
        content = data.get("content", "")

        if filename:
            self.move_to_portfolio(filename, publisher, content)

    def handle_clear_portfolio_files(
        self, payload: Optional[Dict[str, Any]] = None, **kwargs: Any
    ) -> None:
        """Handles ``CLEAR_PORTFOLIO_FILES`` by physically deleting all portfolio ``.txt`` files.

        Args:
            payload: Optional positional dictionary payload (unused).
            **kwargs: Standard unpacked EventBus keyword arguments (unused).
        """
        if os.path.exists(self.portfolio_dir):
            for filename in os.listdir(self.portfolio_dir):
                if filename.endswith(".txt"):
                    file_path = os.path.join(self.portfolio_dir, filename)
                    try:
                        os.remove(file_path)
                    except Exception as e:
                        print(
                            f"[FileIOManager Warning] Failed to delete {filename}: {e}"
                        )