"""Filesystem persistence manager for manuscript drafts, metadata sidecars, and published works.

Handles reading, writing, deleting, archiving, tagging, and listing player-authored
``.txt`` manuscripts and companion ``.meta.json`` sidecars across
``data/in_progress/`` and ``data/portfolio/``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import os
import shutil
import sys
from typing import Any, Dict, List, Optional, Tuple

from engine.event_bus import EventBus


# ==============================================================================
# TYPED FILESYSTEM LIFECYCLE EVENTS
# ==============================================================================


@dataclass(frozen=True)
class AutosaveTriggered:
    """Requests persisting the active editor buffer and attached contract/tag sidecar."""

    filename: str
    content: str
    contract: Optional[Dict[str, Any]] = None
    tags: Optional[List[str]] = None


@dataclass(frozen=True)
class SubmissionApproved:
    """Requests promoting an accepted manuscript into the player's portfolio."""

    filename: str
    publisher: str = "Pulp"
    content: str = ""
    genre: str = ""
    subgenre: str = ""


@dataclass(frozen=True)
class ClearPortfolioFiles:
    """Requests deleting all published manuscript files from ``data/portfolio/``."""


# ==============================================================================
# FILE I/O MANAGER
# ==============================================================================


class FileIOManager:
    """Manages disk I/O, tags, and directory organization for drafts and published manuscripts."""

    def __init__(
        self,
        event_bus: Optional[EventBus] = None,
        base_dir: Optional[str] = None,
    ) -> None:
        self.event_bus = event_bus

        # Resolve writable runtime root: next to the .exe when frozen, or project root in dev
        if base_dir is not None:
            self.base_dir = base_dir
        elif getattr(sys, "frozen", False):
            self.base_dir = os.path.dirname(os.path.abspath(sys.executable))
        else:
            self.base_dir = os.path.dirname(
                os.path.dirname(os.path.abspath(__file__))
            )

        self.in_progress_dir = os.path.join(self.base_dir, "data", "in_progress")
        self.portfolio_dir = os.path.join(self.base_dir, "data", "portfolio")

        os.makedirs(self.in_progress_dir, exist_ok=True)
        os.makedirs(self.portfolio_dir, exist_ok=True)

        self._register_events()

    def _register_events(self) -> None:
        """Subscribes disk persistence handlers to lifecycle events on EventBus."""
        if self.event_bus is not None:
            # Typed dataclass channels
            self.event_bus.subscribe(AutosaveTriggered, self.handle_autosave)
            self.event_bus.subscribe(SubmissionApproved, self.handle_publication)
            self.event_bus.subscribe(
                ClearPortfolioFiles, self.handle_clear_portfolio_files
            )

            # Legacy string channels emitted by SaveAsModal, ContractQueue, and TerminalOS
            self.event_bus.subscribe("AUTOSAVE_TRIGGERED", self.handle_autosave)
            self.event_bus.subscribe("SUBMISSION_APPROVED", self.handle_publication)
            self.event_bus.subscribe(
                "CLEAR_PORTFOLIO_FILES", self.handle_clear_portfolio_files
            )

    @staticmethod
    def _normalize_stem(filename: str) -> str:
        """Strips directory components and a trailing ``.txt`` extension if present."""
        stem = os.path.basename(filename)
        if stem.endswith(".txt"):
            stem = stem[:-4]
        return stem

    @staticmethod
    def normalize_tags(raw_tags: Optional[Any]) -> List[str]:
        """Normalizes comma-separated strings or iterables into unique lowercase tags."""
        if not raw_tags:
            return []
        if isinstance(raw_tags, str):
            parts = raw_tags.split(",")
        elif isinstance(raw_tags, (list, tuple, set)):
            parts = [str(p) for p in raw_tags]
        else:
            return []

        cleaned: List[str] = []
        seen: set[str] = set()
        for part in parts:
            tag = part.strip().lower().lstrip("#")
            if tag and tag not in seen:
                seen.add(tag)
                cleaned.append(tag[:18])
        return cleaned[:8]

    def _get_dir(self, is_portfolio: bool) -> str:
        return self.portfolio_dir if is_portfolio else self.in_progress_dir

    def _read_raw_meta(
        self, filename: str, is_portfolio: bool = False
    ) -> Dict[str, Any]:
        """Reads and normalizes ``<stem>.meta.json`` supporting legacy contract-only sidecars."""
        directory = self._get_dir(is_portfolio)
        safe_base = self._normalize_stem(filename)
        meta_path = os.path.join(directory, f"{safe_base}.meta.json")
        if not os.path.exists(meta_path):
            return {}

        try:
            with open(meta_path, "r", encoding="utf-8") as handle:
                raw = json.load(handle)
        except Exception as exc:
            print(
                f"[FileIOManager] Failed to load metadata sidecar for {filename}: {exc}"
            )
            return {}

        if not isinstance(raw, dict):
            return {}

        # Backward compatibility: legacy sidecars stored the contract dict at top level
        if "contract" not in raw and any(
            k in raw for k in ("publisher", "topic", "genre", "min_words", "is_special_job")
        ):
            legacy_tags = self.normalize_tags(
                [str(raw.get("genre", "")).split("/")[0].strip()]
            )
            return {
                "contract": raw,
                "tags": legacy_tags,
                "word_count": 0,
            }

        return raw

    def _write_raw_meta(
        self,
        filename: str,
        meta: Dict[str, Any],
        is_portfolio: bool = False,
    ) -> None:
        """Persists ``<stem>.meta.json`` or removes it if no contract or tags remain."""
        directory = self._get_dir(is_portfolio)
        safe_base = self._normalize_stem(filename)
        meta_path = os.path.join(directory, f"{safe_base}.meta.json")

        contract = meta.get("contract")
        tags = self.normalize_tags(meta.get("tags"))
        word_count = int(meta.get("word_count", 0) or 0)

        if not contract and not tags and word_count <= 0:
            if os.path.exists(meta_path):
                try:
                    os.remove(meta_path)
                except Exception:
                    pass
            return

        payload: Dict[str, Any] = {
            "tags": tags,
            "word_count": word_count,
            "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M"),
        }
        if isinstance(contract, dict) and contract:
            payload["contract"] = contract

        with open(meta_path, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, indent=2)

    # ==========================================================================
    # DISK READ / WRITE, METADATA & DIRECTORY OPERATIONS
    # ==========================================================================

    def write_draft(
        self,
        filename: str,
        content: str,
        contract: Optional[Dict[str, Any]] = None,
        tags: Optional[List[str]] = None,
    ) -> None:
        """Writes a draft ``.txt`` file and updates its companion ``.meta.json`` sidecar."""
        safe_base = self._normalize_stem(filename)
        txt_path = os.path.join(self.in_progress_dir, f"{safe_base}.txt")

        with open(txt_path, "w", encoding="utf-8") as handle:
            handle.write(content)

        existing_meta = self._read_raw_meta(safe_base, is_portfolio=False)
        if tags is not None:
            resolved_tags = self.normalize_tags(tags)
        elif "tags" in existing_meta:
            resolved_tags = self.normalize_tags(existing_meta.get("tags"))
        elif isinstance(contract, dict) and contract.get("genre"):
            resolved_tags = self.normalize_tags(
                [str(contract.get("genre", "")).split("/")[0].strip()]
            )
        else:
            resolved_tags = []

        self._write_raw_meta(
            safe_base,
            {
                "contract": contract if isinstance(contract, dict) else None,
                "tags": resolved_tags,
                "word_count": len(content.split()),
            },
            is_portfolio=False,
        )

    def read_file(
        self, filename: str, is_portfolio: bool = False
    ) -> Tuple[str, Optional[Dict[str, Any]]]:
        """Reads a ``.txt`` manuscript and its optional contract sidecar from disk."""
        directory = self._get_dir(is_portfolio)
        safe_base = self._normalize_stem(filename)
        txt_path = os.path.join(directory, f"{safe_base}.txt")

        content = ""
        if os.path.exists(txt_path):
            with open(txt_path, "r", encoding="utf-8") as handle:
                content = handle.read()

        contract: Optional[Dict[str, Any]] = None
        if not is_portfolio:
            meta = self._read_raw_meta(safe_base, is_portfolio=False)
            raw_contract = meta.get("contract")
            if isinstance(raw_contract, dict) and raw_contract:
                contract = raw_contract

        return content, contract

    def get_file_metadata(
        self, filename: str, is_portfolio: bool = False
    ) -> Dict[str, Any]:
        """Returns normalized metadata (``tags``, ``word_count``, ``contract``, ``preview``)."""
        directory = self._get_dir(is_portfolio)
        safe_base = self._normalize_stem(filename)
        txt_path = os.path.join(directory, f"{safe_base}.txt")

        content = ""
        if os.path.exists(txt_path):
            try:
                with open(txt_path, "r", encoding="utf-8") as handle:
                    content = handle.read()
            except Exception:
                content = ""

        meta = self._read_raw_meta(safe_base, is_portfolio=is_portfolio)
        tags = self.normalize_tags(meta.get("tags"))
        word_count = int(meta.get("word_count") or len(content.split()))
        contract = meta.get("contract") if isinstance(meta.get("contract"), dict) else None

        # Auto-derive publisher/genre tags on portfolio files if no sidecar exists yet
        if is_portfolio and not tags and "_[" in safe_base and safe_base.endswith("]"):
            pub_part = safe_base.rsplit("_[", 1)[-1][:-1]
            if pub_part:
                tags = self.normalize_tags([pub_part])

        preview = " ".join(content.split())[:140]
        return {
            "filename": f"{safe_base}.txt",
            "stem": safe_base,
            "tags": tags,
            "word_count": word_count,
            "contract": contract,
            "preview": preview,
            "updated_at": str(meta.get("updated_at", "")),
        }

    def set_file_tags(
        self,
        filename: str,
        tags: List[str],
        is_portfolio: bool = False,
    ) -> List[str]:
        """Replaces the tag list on ``filename`` and persists its ``.meta.json`` sidecar."""
        safe_base = self._normalize_stem(filename)
        meta = self._read_raw_meta(safe_base, is_portfolio=is_portfolio)
        info = self.get_file_metadata(safe_base, is_portfolio=is_portfolio)
        normalized = self.normalize_tags(tags)

        self._write_raw_meta(
            safe_base,
            {
                "contract": meta.get("contract"),
                "tags": normalized,
                "word_count": info["word_count"],
            },
            is_portfolio=is_portfolio,
        )
        return normalized

    def get_all_tags(self, is_portfolio: bool = False) -> List[str]:
        """Returns a sorted list of all distinct tags across files in the active folder."""
        tag_set: set[str] = set()
        for fname in self.get_file_list(is_portfolio=is_portfolio):
            meta = self.get_file_metadata(fname, is_portfolio=is_portfolio)
            tag_set.update(meta.get("tags", []))
        return sorted(tag_set)

    def delete_draft(self, filename: str) -> bool:
        """Deletes an in-progress manuscript and any associated metadata sidecars."""
        safe_base = self._normalize_stem(filename)
        if not safe_base:
            return False

        candidate_paths = (
            os.path.join(self.in_progress_dir, f"{safe_base}.txt"),
            os.path.join(self.in_progress_dir, f"{safe_base}.meta.json"),
            os.path.join(self.in_progress_dir, f"{safe_base}.json"),
        )

        deleted_any = False
        for path in candidate_paths:
            if os.path.exists(path):
                try:
                    os.remove(path)
                    deleted_any = True
                except Exception as exc:
                    print(
                        f"[FileIOManager] Failed to delete {os.path.basename(path)}: {exc}"
                    )

        return deleted_any

    def move_to_portfolio(
        self,
        filename: str,
        publisher: str,
        content: str = "",
        genre: str = "",
        subgenre: str = "",
    ) -> bool:
        """Promotes an approved draft to ``data/portfolio/`` and carries over tags."""
        safe_base = self._normalize_stem(filename)
        src_txt = os.path.join(self.in_progress_dir, f"{safe_base}.txt")
        src_meta = os.path.join(self.in_progress_dir, f"{safe_base}.meta.json")

        existing_meta = self._read_raw_meta(safe_base, is_portfolio=False)
        carried_tags = self.normalize_tags(
            list(existing_meta.get("tags", [])) + [publisher, genre, subgenre]
        )

        dest_stem = f"{safe_base}_[{publisher}]"
        dest_txt = os.path.join(self.portfolio_dir, f"{dest_stem}.txt")

        if os.path.exists(src_meta):
            try:
                os.remove(src_meta)
            except Exception:
                pass

        moved = False
        if os.path.exists(src_txt):
            shutil.move(src_txt, dest_txt)
            moved = True
        elif content:
            with open(dest_txt, "w", encoding="utf-8") as handle:
                handle.write(content)
            moved = True

        if moved:
            final_text = content
            if not final_text and os.path.exists(dest_txt):
                try:
                    with open(dest_txt, "r", encoding="utf-8") as handle:
                        final_text = handle.read()
                except Exception:
                    final_text = ""
            self._write_raw_meta(
                dest_stem,
                {
                    "tags": carried_tags,
                    "word_count": len(final_text.split()),
                },
                is_portfolio=True,
            )

        return moved

    def get_file_list(self, is_portfolio: bool = False) -> List[str]:
        """Returns a sorted list of ``.txt`` filenames in drafts or portfolio storage."""
        directory = self._get_dir(is_portfolio)
        if os.path.exists(directory):
            return sorted(
                name for name in os.listdir(directory) if name.endswith(".txt")
            )
        return []

    def get_file_entries(
        self,
        is_portfolio: bool = False,
        search_query: str = "",
        tag_filter: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Returns filtered metadata entries matching ``search_query`` and ``tag_filter``."""
        query = search_query.strip().lower()
        active_tag = (tag_filter or "").strip().lower()

        entries: List[Dict[str, Any]] = []
        for fname in self.get_file_list(is_portfolio=is_portfolio):
            meta = self.get_file_metadata(fname, is_portfolio=is_portfolio)
            tags = meta.get("tags", [])

            if active_tag and active_tag not in tags:
                continue

            if query:
                haystack = " ".join(
                    [
                        meta["filename"].lower(),
                        " ".join(tags),
                        meta.get("preview", "").lower(),
                    ]
                )
                if query not in haystack:
                    continue

            entries.append(meta)

        return entries

    # ==========================================================================
    # EVENTBUS HANDLERS
    # ==========================================================================

    def handle_autosave(
        self, event: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Persists the active draft, contract, and tags when an autosave event is emitted."""
        if isinstance(event, AutosaveTriggered):
            filename, content, contract, tags = (
                event.filename,
                event.content,
                event.contract,
                event.tags,
            )
        else:
            data = event if isinstance(event, dict) else kwargs
            filename = data.get("filename")
            content = data.get("content")
            contract = data.get("contract")
            tags = data.get("tags")

        if filename and content is not None:
            self.write_draft(filename, content, contract=contract, tags=tags)

    def handle_publication(
        self, event: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Archives an approved manuscript and its tags to the player's portfolio."""
        if isinstance(event, SubmissionApproved):
            filename, publisher, content, genre, subgenre = (
                event.filename,
                event.publisher,
                event.content,
                event.genre,
                event.subgenre,
            )
        else:
            data = event if isinstance(event, dict) else kwargs
            filename = data.get("filename")
            publisher = data.get("publisher", "Pulp")
            content = data.get("content", "")
            genre = data.get("genre", "")
            subgenre = data.get("subgenre", "")

        if filename:
            self.move_to_portfolio(
                filename,
                publisher,
                content=content,
                genre=genre,
                subgenre=subgenre,
            )

    def handle_clear_portfolio_files(
        self, event: Optional[Any] = None, **kwargs: Any
    ) -> None:
        """Removes all published ``.txt`` manuscripts and sidecars from ``data/portfolio/``."""
        if not os.path.exists(self.portfolio_dir):
            return

        for filename in os.listdir(self.portfolio_dir):
            if filename.endswith(".txt") or filename.endswith(".meta.json"):
                file_path = os.path.join(self.portfolio_dir, filename)
                try:
                    os.remove(file_path)
                except Exception as exc:
                    print(f"[FileIOManager] Failed to delete {filename}: {exc}")