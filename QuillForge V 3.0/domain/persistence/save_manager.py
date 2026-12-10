"""Headless SaveManager orchestrating GameState, SQLite repositories, and EventBus."""

from __future__ import annotations

from dataclasses import asdict, is_dataclass
from datetime import date
import os
import sys
from typing import Any, Dict, List, Optional, Tuple

from domain.persistence.game_state import (
    AchievementUnlocked,
    ActiveContractsUpdated,
    BalanceUpdated,
    GameState,
    PlayerLevelUp,
    PublishStreakUpdated,
    SaveSlotReset,
    SpecialJobCompleted,
    SpecialJobUpdated,
)
from domain.persistence.repositories import (
    ContractsRepository,
    PlayerRepository,
    PortfolioRepository,
)
from domain.persistence.save_schema import (
    ALLOWED_SLOTS,
    init_database,
    normalize_slot_name,
    resolve_saves_dir,
    scan_available_slots,
    wipe_database,
)
from engine.file_io_manager import ClearPortfolioFiles

try:
    from engine.debug_manager import (
        DebugAddFunds,
        DebugClearPortfolio,
        DebugResetSaveSlot,
    )
except ImportError:  # pragma: no cover - keeps domain importable in headless environments
    DebugAddFunds = None  # type: ignore[assignment,misc]
    DebugClearPortfolio = None  # type: ignore[assignment,misc]
    DebugResetSaveSlot = None  # type: ignore[assignment,misc]

__all__ = ["SaveManager"]


def _resolve_runtime_root() -> str:
    """Resolves writable runtime root: next to the .exe when frozen, or project root in dev."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(
        os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    )


class SaveManager:
    """Facade coordinating in-memory GameState, SQLite repositories, and EventBus."""

    ALLOWED_SLOTS = ALLOWED_SLOTS

    def __init__(
        self,
        slot_name: str = "save_slot_1",
        event_bus: Optional[Any] = None,
    ) -> None:
        self.slot_name = normalize_slot_name(slot_name)
        self.event_bus = event_bus

        self.base_dir = _resolve_runtime_root()
        self.data_dir = resolve_saves_dir(self.base_dir)
        self.db_path = os.path.join(self.data_dir, f"{self.slot_name}.db")

        init_database(self.db_path)

        self.state = GameState()
        self.player_repo = PlayerRepository(self.db_path)
        self.contracts_repo = ContractsRepository(self.db_path)
        self.portfolio_repo = PortfolioRepository(self.db_path)

        self._refresh_cache()
        self._register_event_listeners()

    def _refresh_cache(self) -> None:
        """Synchronizes in-memory GameState stats from SQLite."""
        (
            coins,
            level,
            exp,
            publish_streak,
            last_publish_date,
        ) = self.player_repo.fetch_full_stats()
        self.state.sync(
            coins=coins,
            level=level,
            exp=exp,
            publish_streak=publish_streak,
            last_publish_date=last_publish_date,
        )

    def _emit(self, typed_event: Any, legacy_name: str, **kwargs: Any) -> None:
        """Dispatches both typed dataclass events and legacy string events."""
        if self.event_bus is not None and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(typed_event)
            self.event_bus.emit(legacy_name, **kwargs)

    def _register_event_listeners(self) -> None:
        """Subscribes persistence handlers to inbound EventBus signals."""
        if self.event_bus is None or not hasattr(self.event_bus, "subscribe"):
            return

        # Typed debug dataclass channels
        if DebugAddFunds is not None:
            self.event_bus.subscribe(DebugAddFunds, self._on_event_add_funds)
        if DebugClearPortfolio is not None:
            self.event_bus.subscribe(
                DebugClearPortfolio, self._on_event_clear_portfolio
            )
        if DebugResetSaveSlot is not None:
            self.event_bus.subscribe(
                DebugResetSaveSlot, self._on_event_reset_save_slot
            )

        # Legacy string channels & domain lifecycle events
        self.event_bus.subscribe("DEBUG_ADD_FUNDS", self._on_event_add_funds)
        self.event_bus.subscribe("DEBUG_CLEAR_PORTFOLIO", self._on_event_clear_portfolio)
        self.event_bus.subscribe("DEBUG_RESET_SAVE_SLOT", self._on_event_reset_save_slot)
        self.event_bus.subscribe("SUBMISSION_APPROVED", self._on_submission_approved)
        self.event_bus.subscribe("UNLOCK_ACHIEVEMENT", self._on_unlock_achievement)
        self.event_bus.subscribe(
            "ACTIVE_CONTRACTS_UPDATED", self._on_active_contracts_updated
        )
        self.event_bus.subscribe("PROJECT_ACCEPTED", self._on_project_accepted)
        self.event_bus.subscribe("SPECIAL_JOB_ACCEPTED", self._on_special_job_accepted)
        self.event_bus.subscribe(
            "SPECIAL_JOB_READY_TO_TURN_IN", self._on_special_job_ready_to_turn_in
        )
        self.event_bus.subscribe("SPECIAL_JOB_ABANDONED", self._on_special_job_abandoned)

    @staticmethod
    def _extract_payload(
        payload: Optional[Any], kwargs: Dict[str, Any]
    ) -> Dict[str, Any]:
        if is_dataclass(payload) and not isinstance(payload, type):
            return asdict(payload)
        return payload if isinstance(payload, dict) else kwargs

    # ------------------------------------------------------------------
    # EventBus Subscriber Adapters
    # ------------------------------------------------------------------

    def _on_event_add_funds(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        self.add_funds(int(data.get("amount", 1000)))

    def _on_event_clear_portfolio(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        self.clear_portfolio()
        if self.event_bus is not None and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(ClearPortfolioFiles())

    def _on_event_reset_save_slot(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        target_slot = data.get("slot_name")
        if not target_slot or str(target_slot) == self.slot_name:
            self.reset_current_slot()
        else:
            self.reset_slot(str(target_slot))

    def _on_active_contracts_updated(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        contracts = data.get("contracts", [])
        if isinstance(contracts, list):
            self.save_active_contracts(contracts)

    def _on_submission_approved(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        filename = data.get("filename", "untitled")
        publisher = data.get("publisher", "Pulp")
        genre = data.get("genre", "General")
        subgenre = data.get("subgenre", "")
        content = data.get("content", "")
        payout = int(data.get("payout", 0))
        grade = str(data.get("grade", ""))

        raw_score = data.get("score", 0)
        if isinstance(raw_score, float) and 0.0 <= raw_score <= 1.0:
            score = int(round(raw_score * 100))
        else:
            score = int(raw_score)

        word_count = int(
            data.get("word_count", len(content.split()) if content else 0)
        )
        exp_gained = int(
            data.get("exp_reward", max(10, (payout // 2) + (word_count // 10)))
        )

        special_job_id = data.get("special_job_id")
        if data.get("is_special_job") or special_job_id:
            job_id = str(special_job_id or data.get("contract_id") or "")
            if job_id:
                self.mark_special_job_ready_to_turn_in(
                    job_id=job_id,
                    payout=payout,
                    exp_reward=exp_gained,
                    score=score,
                    grade=grade,
                    title=str(data.get("title", filename)),
                    content=content,
                )
            return

        self.save_published_work(
            filename=filename,
            title=filename,
            publisher=publisher,
            genre=genre,
            subgenre=subgenre,
            content=content,
            payout=payout,
            score=score,
            word_count=word_count,
        )
        self.add_exp(exp_gained)

    def _on_unlock_achievement(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        achievement_id = data.get("achievement_id")
        if achievement_id:
            self.unlock_achievement(str(achievement_id))

    def _on_project_accepted(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        project_id = data.get("project_id")
        if project_id:
            self.accept_project(str(project_id))

    def _on_special_job_accepted(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        job_id = data.get("job_id")
        if job_id:
            self.accept_special_job(str(job_id))

    def _on_special_job_ready_to_turn_in(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        job_id = data.get("job_id")
        if job_id:
            self.mark_special_job_ready_to_turn_in(
                job_id=str(job_id),
                payout=int(data.get("payout", 0)),
                exp_reward=int(data.get("exp_reward", 0)),
                score=int(data.get("score", 0)),
                grade=str(data.get("grade", "")),
                title=str(data.get("title", "")),
                content=str(data.get("content", "")),
            )

    def _on_special_job_abandoned(
        self, payload: Optional[Any] = None, **kwargs: Any
    ) -> None:
        data = self._extract_payload(payload, kwargs)
        job_id = data.get("job_id")
        if job_id:
            self.abandon_special_job(str(job_id))

    # ------------------------------------------------------------------
    # Save Slot Reset & Multi-Slot Discovery
    # ------------------------------------------------------------------

    def reset_current_slot(self) -> None:
        """Wipes all progression tables for the active save slot only."""
        prev_coins = self.state.coins
        wipe_database(self.db_path)
        self.state.reset()

        self._emit(
            BalanceUpdated(new_balance=0, delta=-prev_coins),
            "BALANCE_UPDATED",
            new_balance=0,
            delta=-prev_coins,
        )
        self._emit(
            PublishStreakUpdated(streak_days=0, multiplier=1.0, last_publish_date=""),
            "PUBLISH_STREAK_UPDATED",
            streak_days=0,
            multiplier=1.0,
            last_publish_date="",
        )
        self._emit(
            ActiveContractsUpdated(contracts=[]),
            "ACTIVE_CONTRACTS_UPDATED",
            contracts=[],
        )
        self._emit(
            SpecialJobUpdated(job_id=None, status=None),
            "SPECIAL_JOB_UPDATED",
            job_id=None,
            status=None,
        )
        self._emit(
            SaveSlotReset(slot_name=self.slot_name),
            "SAVE_SLOT_RESET",
            slot_name=self.slot_name,
        )

    @classmethod
    def reset_slot(cls, slot_name: str) -> bool:
        """Wipes a specific save slot database on disk by slot identifier."""
        if slot_name not in cls.ALLOWED_SLOTS and not slot_name.startswith("save_slot_"):
            return False
        temp_manager = cls(slot_name=slot_name, event_bus=None)
        temp_manager.reset_current_slot()
        return True

    @classmethod
    def get_available_slots(cls) -> List[Dict[str, Any]]:
        """Scans ``data/saves`` for existing slot databases and returns metadata."""
        return scan_available_slots(_resolve_runtime_root())

    # ------------------------------------------------------------------
    # Daily Publishing Streak (1..7 Days, 1.0x..1.6x Payout Multiplier)
    # ------------------------------------------------------------------

    @property
    def publish_streak(self) -> int:
        """Current active consecutive-day publishing streak (0 if inactive/broken)."""
        return self.state.active_publish_streak()

    @property
    def last_publish_date(self) -> str:
        """ISO ``YYYY-MM-DD`` date of the most recent publication on this save slot."""
        return self.state.last_publish_date

    def get_publish_streak_info(
        self, today: Optional[date] = None
    ) -> Tuple[int, float]:
        """Returns ``(effective_streak_days, payout_multiplier)`` for a submission today."""
        streak_days, multiplier, _ = self.state.preview_publish_streak(today=today)
        return streak_days, multiplier

    def record_daily_publication(
        self, today: Optional[date] = None
    ) -> Tuple[int, float]:
        """Updates and persists the save slot's daily publishing streak on publication."""
        streak_days, multiplier, today_iso = self.state.preview_publish_streak(
            today=today
        )
        self.player_repo.set_publish_streak(
            streak_days=streak_days,
            last_publish_date=today_iso,
        )
        self.state.publish_streak = streak_days
        self.state.last_publish_date = today_iso

        if streak_days >= 7 and not self.is_achievement_unlocked("dedicated_author"):
            self.unlock_achievement("dedicated_author")

        self._emit(
            PublishStreakUpdated(
                streak_days=streak_days,
                multiplier=multiplier,
                last_publish_date=today_iso,
            ),
            "PUBLISH_STREAK_UPDATED",
            streak_days=streak_days,
            multiplier=multiplier,
            last_publish_date=today_iso,
        )
        return streak_days, multiplier

    # ------------------------------------------------------------------
    # Active Contracts & NPC Special Writing Jobs
    # ------------------------------------------------------------------

    def save_active_contracts(self, contracts: List[Dict[str, Any]]) -> None:
        self.contracts_repo.save_active_contracts(contracts)

    def get_active_contracts(self) -> List[Dict[str, Any]]:
        return self.contracts_repo.get_active_contracts()

    def accept_special_job(self, job_id: str) -> bool:
        existing_active = self.get_active_special_job_id()
        if existing_active and existing_active != job_id:
            return False

        self.contracts_repo.accept_special_job(job_id)
        self._emit(
            SpecialJobUpdated(job_id=job_id, status="ACCEPTED"),
            "SPECIAL_JOB_UPDATED",
            job_id=job_id,
            status="ACCEPTED",
        )
        return True

    def abandon_special_job(self, job_id: str) -> None:
        self.contracts_repo.abandon_special_job(job_id)
        self._emit(
            SpecialJobUpdated(job_id=job_id, status=None),
            "SPECIAL_JOB_UPDATED",
            job_id=job_id,
            status=None,
        )

    def mark_special_job_ready_to_turn_in(
        self,
        job_id: str,
        payout: int = 0,
        exp_reward: int = 0,
        score: int = 0,
        grade: str = "",
        title: str = "",
        content: str = "",
    ) -> None:
        self.contracts_repo.mark_special_job_ready(
            job_id=job_id,
            payout=payout,
            exp_reward=exp_reward,
            score=score,
            grade=grade,
            title=title,
            content=content,
        )
        self._emit(
            SpecialJobUpdated(job_id=job_id, status="READY_TO_TURN_IN"),
            "SPECIAL_JOB_UPDATED",
            job_id=job_id,
            status="READY_TO_TURN_IN",
        )

    def complete_special_job(
        self,
        job_id: str,
        fallback_payout: int = 0,
        fallback_exp: int = 0,
        publisher: str = "Client",
        genre: str = "General",
    ) -> Dict[str, Any]:
        record = self.get_special_job_state(job_id)
        if not record or record.get("status") != "READY_TO_TURN_IN":
            return {"completed": False}

        payout = int(record.get("pending_payout") or fallback_payout)
        exp_reward = int(record.get("pending_exp") or fallback_exp)
        score = int(record.get("best_score") or 0)
        grade = str(record.get("grade") or "")
        submitted_title = str(record.get("submitted_title") or job_id)
        submitted_content = str(record.get("submitted_content") or "")

        self.contracts_repo.mark_special_job_completed(job_id)

        if submitted_content:
            self.save_published_work(
                filename=submitted_title,
                title=submitted_title,
                publisher=publisher,
                genre=genre,
                subgenre="Special Commission",
                content=submitted_content,
                payout=payout,
                score=score,
                word_count=len(submitted_content.split()),
            )
        else:
            self.record_daily_publication()
            if payout > 0:
                self.add_funds(payout)

        if exp_reward > 0:
            self.add_exp(exp_reward)

        self._emit(
            SpecialJobUpdated(job_id=job_id, status="COMPLETED"),
            "SPECIAL_JOB_UPDATED",
            job_id=job_id,
            status="COMPLETED",
        )
        self._emit(
            SpecialJobCompleted(
                job_id=job_id,
                payout=payout,
                exp_reward=exp_reward,
                grade=grade,
                score=score,
            ),
            "SPECIAL_JOB_COMPLETED",
            job_id=job_id,
            payout=payout,
            exp_reward=exp_reward,
            grade=grade,
            score=score,
        )

        return {
            "completed": True,
            "job_id": job_id,
            "payout": payout,
            "exp_reward": exp_reward,
            "grade": grade,
            "score": score,
        }

    def get_special_job_state(self, job_id: str) -> Optional[Dict[str, Any]]:
        return self.contracts_repo.get_special_job_state(job_id)

    def get_active_special_job_id(self) -> Optional[str]:
        return self.contracts_repo.get_active_special_job_id()

    def get_active_special_job_record(self) -> Optional[Dict[str, Any]]:
        active_id = self.get_active_special_job_id()
        return self.get_special_job_state(active_id) if active_id else None

    def get_completed_special_jobs(self) -> List[str]:
        return self.contracts_repo.get_completed_special_jobs()

    # ------------------------------------------------------------------
    # Zero-Latency Cache Properties, Wallet & Progression
    # ------------------------------------------------------------------

    @property
    def balance(self) -> int:
        return self.state.coins

    @property
    def coins(self) -> int:
        return self.state.coins

    @property
    def funds(self) -> int:
        return self.state.coins

    @property
    def level(self) -> int:
        return self.state.level

    @property
    def exp(self) -> int:
        return self.state.exp

    def get_balance(self) -> int:
        return self.state.coins

    def update_funds(self, amount: int) -> bool:
        delta = int(amount)
        if delta < 0 and not self.state.can_afford(abs(delta)):
            return False
        if delta == 0:
            return True

        self.player_repo.adjust_coins(delta)
        self.state.coins += delta

        self._emit(
            BalanceUpdated(new_balance=self.state.coins, delta=delta),
            "BALANCE_UPDATED",
            new_balance=self.state.coins,
            delta=delta,
        )
        return True

    def add_funds(self, amount: int) -> bool:
        return self.update_funds(amount)

    def deduct_funds(self, amount: int) -> bool:
        return self.update_funds(-abs(amount))

    def get_player_progression(self) -> Tuple[int, int]:
        return self.state.level, self.state.exp

    def add_exp(self, exp_amount: int) -> bool:
        gain = int(exp_amount)
        if gain <= 0:
            return False

        new_level, new_exp, leveled_up = self.state.compute_exp_gain(gain)
        self.player_repo.set_progression(level=new_level, exp=new_exp)
        self.state.level = new_level
        self.state.exp = new_exp

        if self.state.level >= 2 and not self.is_achievement_unlocked("rising_star"):
            self.unlock_achievement("rising_star")

        if leveled_up:
            self._emit(
                PlayerLevelUp(new_level=self.state.level),
                "PLAYER_LEVEL_UP",
                new_level=self.state.level,
            )

        return leveled_up

    # ------------------------------------------------------------------
    # Achievements, Published Portfolio & Community Projects
    # ------------------------------------------------------------------

    def unlock_achievement(self, achievement_id: str) -> None:
        self.player_repo.record_achievement(achievement_id)
        self._emit(
            AchievementUnlocked(achievement_id=achievement_id),
            "ACHIEVEMENT_UNLOCKED",
            achievement_id=achievement_id,
        )

    def is_achievement_unlocked(self, achievement_id: str) -> bool:
        return self.player_repo.is_achievement_unlocked(achievement_id)

    def get_unlocked_achievements(self) -> List[str]:
        return self.player_repo.get_unlocked_achievements()

    def save_published_work(
        self,
        filename: str = "",
        title: str = "",
        publisher: str = "Pulp",
        genre: str = "General",
        subgenre: str = "",
        content: str = "",
        payout: int = 0,
        score: int = 0,
        word_count: int = 0,
        **kwargs: Any,
    ) -> None:
        display_title = title or filename or "Untitled Manuscript"
        self.portfolio_repo.insert_work(
            filename=filename,
            title=display_title,
            publisher=publisher,
            genre=genre,
            subgenre=subgenre,
            content=content,
            payout=payout,
            score=score,
            word_count=word_count,
        )
        self.record_daily_publication()
        if payout > 0:
            self.add_funds(payout)

    def get_published_works(self) -> List[Tuple]:
        return self.portfolio_repo.get_all_works()

    def get_published_count(self) -> int:
        return self.portfolio_repo.get_work_count()

    def clear_portfolio(self) -> None:
        self.portfolio_repo.clear_works()

    def accept_project(self, project_id: str) -> None:
        self.portfolio_repo.accept_project(project_id)

    def is_project_accepted(self, project_id: str) -> bool:
        return self.portfolio_repo.is_project_accepted(project_id)

    def get_accepted_projects(self) -> List[str]:
        return self.portfolio_repo.get_accepted_projects()

    def get_project_investment(self, project_id: str) -> int:
        return self.portfolio_repo.get_project_investment(project_id)

    def get_funded_projects(self) -> Dict[str, int]:
        return self.portfolio_repo.get_funded_projects()

    def is_project_completed(self, project_id: str) -> bool:
        return self.portfolio_repo.is_project_completed(project_id)

    def invest_in_project(
        self, project_id: str, amount: int, mark_completed: bool = False
    ) -> bool:
        invest_amount = int(amount)
        if invest_amount <= 0 or not self.deduct_funds(invest_amount):
            return False
        self.portfolio_repo.record_investment(
            project_id=project_id,
            amount=invest_amount,
            mark_completed=mark_completed,
        )
        return True