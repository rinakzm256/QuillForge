"""Stateful NPC conversation, project acceptance, donation, and special job controller."""

from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional

from modules.projects import CommunityProject, ProjectCatalog
from modules.special_jobs import SpecialJob, SpecialJobCatalog
from .options import (
    CloseMenuOption,
    CustomActionOption,
    DialogueChoiceOption,
    NPCMenuOption,
    ProjectAcceptOption,
    ProjectDonateOption,
    ProjectInspectOption,
    SpecialJobAbandonOption,
    SpecialJobAcceptOption,
    SpecialJobInspectOption,
    SpecialJobTurnInOption,
)


class NPCMenuSession:
    """Encapsulates active NPC dialogue state, projects, donations, and special writing jobs."""

    def __init__(
        self,
        event_bus: Optional[Any] = None,
        save_manager: Optional[Any] = None,
        on_close_callback: Optional[Callable[[], None]] = None,
    ) -> None:
        self.event_bus = event_bus
        self.save_manager = save_manager
        self._on_close_callback = on_close_callback

        # Active NPC Context
        self.npc_id: str = ""
        self.npc_name: str = ""
        self.npc_title: str = ""
        self.splash_art_path: Optional[str] = None
        self.dialogue_root: str = "greeting"
        self.dialogue_nodes: Dict[str, Any] = {}
        self.offered_projects: List[str] = []
        self.offered_jobs: List[str] = []
        self.custom_actions: List[Dict[str, Any]] = []

        # Transient Conversation, Funding & Commission State
        self.current_node_id: str = "greeting"
        self.active_project_id: Optional[str] = None
        self.active_special_job_id: Optional[str] = None
        self.status_banner: str = ""
        self.selected_option_idx: int = 0
        self.text_scroll_offset: int = 0
        self.options_scroll_offset: int = 0
        self.options: List[NPCMenuOption] = []

        self.project_catalog = ProjectCatalog(save_manager=save_manager)
        self.special_job_catalog = SpecialJobCatalog(save_manager=save_manager)

    def load_npc(self, npc: Optional[Any] = None, **kwargs: Any) -> None:
        """Initializes session state from an NPC entity and/or unpacked EventBus payload."""
        self.npc_id = str(kwargs.get("npc_id", getattr(npc, "npc_id", "npc")))
        self.npc_name = str(kwargs.get("name", getattr(npc, "name", "Townsperson")))
        self.npc_title = str(kwargs.get("title", getattr(npc, "title", "")))
        self.splash_art_path = kwargs.get(
            "splash_art_path", getattr(npc, "splash_art_path", None)
        )
        self.dialogue_root = str(
            kwargs.get("dialogue_root", getattr(npc, "dialogue_root", "greeting"))
        )
        self.dialogue_nodes = dict(
            kwargs.get("dialogue_nodes", getattr(npc, "dialogue_nodes", {})) or {}
        )
        self.offered_projects = list(
            kwargs.get("offered_projects", getattr(npc, "offered_projects", [])) or []
        )
        self.offered_jobs = list(
            kwargs.get("offered_jobs", getattr(npc, "offered_jobs", [])) or []
        )
        self.custom_actions = list(
            kwargs.get("custom_actions", getattr(npc, "custom_actions", [])) or []
        )

        self.project_catalog.save_manager = self.save_manager
        self.project_catalog.reload()
        self.special_job_catalog.save_manager = self.save_manager
        self.special_job_catalog.reload()

        self.active_project_id = None
        self.active_special_job_id = None
        self.status_banner = ""
        self.set_dialogue_node(self.dialogue_root)

    def close(self) -> None:
        """Signals the parent modal view to close."""
        if self._on_close_callback is not None:
            self._on_close_callback()

    def get_wallet_balance(self) -> int:
        """Returns the player's current coin balance from ``SaveManager``."""
        if self.save_manager and hasattr(self.save_manager, "get_balance"):
            try:
                return int(self.save_manager.get_balance())
            except Exception:
                return 0
        return 0

    def _resolve_completion_node(self, proj: CommunityProject) -> Optional[str]:
        """Finds a matching custom thank-you dialogue node in ``dialogue_nodes`` if defined."""
        candidates: List[str] = [
            f"complete_{proj.id}",
            f"{proj.id}_complete",
        ]
        world_effects = getattr(proj, "world_effects", None)
        if isinstance(world_effects, dict):
            flag = str(world_effects.get("completion_dialogue_flag", "")).strip()
            if flag:
                candidates.append(flag)

        for node_key in candidates:
            if node_key in self.dialogue_nodes:
                return node_key
        return None

    def _resolve_special_job_completion_node(self, job: SpecialJob) -> Optional[str]:
        """Finds a matching thank-you dialogue node for a turned-in special job if defined."""
        candidates: List[str] = []
        if job.completion_dialogue_node:
            candidates.append(job.completion_dialogue_node.strip())
        candidates.extend([
            f"complete_{job.id}",
            f"{job.id}_complete",
        ])
        for node_key in candidates:
            if node_key and node_key in self.dialogue_nodes:
                return node_key
        return None

    def _format_special_job_body(self, job: SpecialJob) -> str:
        """Builds formatted brief, progress, turn-in, or thank-you text for a special job."""
        status, lock_reason = self.special_job_catalog.get_job_status(job.id)
        saved_rec = (
            self.save_manager.get_special_job_state(job.id)
            if self.save_manager and hasattr(self.save_manager, "get_special_job_state")
            else None
        )

        if status == "COMPLETED":
            return "\n".join([
                f"{job.title}  —  COMMISSION COMPLETED",
                f"Thank you for delivering such remarkable work on '{job.title}'! "
                f"Here is your payment as promised.",
            ])

        if status == "READY_TO_TURN_IN":
            grade = str((saved_rec or {}).get("grade", ""))
            pending_pay = int((saved_rec or {}).get("pending_payout") or job.base_pay)
            pending_exp = int((saved_rec or {}).get("pending_exp") or job.exp_reward)
            grade_label = f"Grade {grade} • " if grade else ""
            return "\n".join([
                f"{job.title}  —  READY TO TURN IN",
                f"{grade_label}Reward Ready: ${pending_pay:,} (+{pending_exp} EXP)",
                "Select 'Turn In & Collect Reward' to deliver your manuscript and collect payment.",
            ])

        kw_str = ", ".join(job.boost_keywords) if job.boost_keywords else "None"
        specs_line = (
            f"Genre: {job.genre}  |  Target: {job.target_words}w  |  "
            f"Base Pay: ${job.base_pay:,}"
        )

        if status == "ACCEPTED":
            return "\n".join([
                f"{job.title}  —  IN PROGRESS (Special Slot)",
                specs_line,
                f"Keywords: {kw_str}",
                job.prompt,
                "Write and submit this piece in your PC Editor, then return here to collect your reward.",
            ])

        if status == "LOCKED":
            return "\n".join([
                f"{job.title}  —  LOCKED",
                lock_reason,
                job.prompt,
            ])

        # status == "AVAILABLE"
        parts = [
            f"{job.title}  —  SPECIAL COMMISSION",
            specs_line,
            f"Keywords: {kw_str}",
            job.prompt,
        ]
        active_other = self.special_job_catalog.get_active_special_job()
        if active_other is not None and active_other.id != job.id:
            parts.append(
                f"Note: Special Slot occupied by '{active_other.title}'. "
                f"Complete or abandon it before taking another commission."
            )
        return "\n".join(parts)

    def get_active_body_text(self) -> str:
        """Returns the formatted dialogue, project, or special job text for the speech panel."""
        if self.active_special_job_id:
            job = self.special_job_catalog.get(self.active_special_job_id)
            if job is not None:
                body_text = self._format_special_job_body(job)
            else:
                body_text = "Commission details unavailable."
        elif self.active_project_id:
            proj = self.project_catalog.get(self.active_project_id)
            if proj is not None:
                status, lock_reason = self.project_catalog.get_project_status(proj.id)
                invested = self.project_catalog.get_invested_amount(proj.id)

                if status == "COMPLETED":
                    custom_thanks = str(getattr(proj, "completion_text", "")).strip()
                    thanks_msg = custom_thanks or (
                        f"Thank you so much for funding {proj.title}! "
                        f"The whole town is going to benefit from your generosity."
                    )
                    parts = [
                        f"{proj.title} (Tier {proj.tier})  —  FULLY FUNDED",
                        thanks_msg,
                    ]
                    if proj.perk_desc:
                        parts.append(f"Unlocked Perk ({proj.perk_name}): {proj.perk_desc}")
                    body_text = "\n".join(parts)
                else:
                    if status == "LOCKED":
                        header_line = f"{proj.title} (Tier {proj.tier})  —  LOCKED"
                        gate_line = f"{lock_reason}\n"
                    elif status == "AVAILABLE":
                        header_line = (
                            f"{proj.title} (Tier {proj.tier})  —  Goal: ${proj.goal:,}"
                        )
                        gate_line = "Accept this project to track and fund it.\n"
                    else:
                        header_line = (
                            f"{proj.title} (Tier {proj.tier})  —  "
                            f"Funded: ${invested:,} / ${proj.goal:,}"
                        )
                        gate_line = ""

                    perk_line = (
                        f"Perk ({proj.perk_name}): {proj.perk_desc}"
                        if proj.perk_desc
                        else ""
                    )
                    parts = [header_line]
                    if gate_line:
                        parts.append(gate_line.rstrip())
                    if proj.desc:
                        parts.append(proj.desc)
                    if perk_line:
                        parts.append(perk_line)
                    body_text = "\n".join(parts)
            else:
                body_text = "Project details unavailable."
        else:
            node = self.dialogue_nodes.get(self.current_node_id, {})
            body_text = str(node.get("text", "..."))

        if self.status_banner:
            body_text = f"[{self.status_banner}]\n{body_text}"
        return body_text

    def set_dialogue_node(self, node_id: str) -> None:
        """Switches to a dialogue node and rebuilds polymorphic interaction options.

        Projects and special jobs locked behind prerequisites or ``min_level``
        requirements, as well as non-repeatable items already marked ``COMPLETED``,
        are omitted from NPC dialogue.
        """
        self.active_project_id = None
        self.active_special_job_id = None
        self.current_node_id = node_id
        self.text_scroll_offset = 0
        self.options_scroll_offset = 0
        self.selected_option_idx = 0

        node = self.dialogue_nodes.get(node_id, {})
        built_options: List[NPCMenuOption] = []

        for choice in node.get("choices", []):
            if isinstance(choice, dict):
                built_options.append(
                    DialogueChoiceOption(
                        label=str(choice.get("label", "Continue")),
                        next_node=choice.get("next_node"),
                    )
                )

        # Surface offered Special Writing Jobs on root (or nodes flagged show_jobs)
        show_jobs = (node_id == self.dialogue_root) or bool(
            node.get("show_jobs", False)
        )
        if show_jobs:
            jobs: List[SpecialJob] = self.special_job_catalog.get_jobs_for_npc(
                self.npc_id, self.offered_jobs
            )
            for job in jobs:
                status, _ = self.special_job_catalog.get_job_status(job.id)
                if status in ("LOCKED", "COMPLETED"):
                    continue

                if status == "READY_TO_TURN_IN":
                    status_tag = "TURN IN!"
                elif status == "ACCEPTED":
                    status_tag = "IN PROGRESS"
                else:
                    status_tag = f"NEW • ${job.base_pay:,}"

                built_options.append(
                    SpecialJobInspectOption(
                        job_id=job.id,
                        label=f"Commission: {job.title}",
                        sublabel=status_tag,
                        enabled=True,
                    )
                )

        # Surface offered Community Projects on root (or nodes flagged show_projects)
        show_projects = (node_id == self.dialogue_root) or bool(
            node.get("show_projects", False)
        )
        if show_projects:
            projects: List[CommunityProject] = self.project_catalog.get_projects_for_npc(
                self.npc_id, self.offered_projects
            )
            for proj in projects:
                status, _ = self.project_catalog.get_project_status(proj.id)
                if status in ("LOCKED", "COMPLETED"):
                    continue

                invested = self.project_catalog.get_invested_amount(proj.id)
                if status == "AVAILABLE":
                    status_tag = f"NEW • ${proj.goal:,}"
                else:
                    status_tag = f"${invested:,}/${proj.goal:,}"

                built_options.append(
                    ProjectInspectOption(
                        project_id=proj.id,
                        label=f"Project: {proj.title}",
                        sublabel=status_tag,
                        enabled=True,
                    )
                )

        if node_id == self.dialogue_root and self.custom_actions:
            for act in self.custom_actions:
                if isinstance(act, dict) and act.get("action"):
                    built_options.append(
                        CustomActionOption(
                            label=str(act.get("label", act["action"])),
                            action=str(act["action"]),
                            payload=act.get("payload", {}),
                            close_on_select=bool(act.get("close_on_select", True)),
                        )
                    )

        if node_id != self.dialogue_root and not built_options:
            built_options.append(
                DialogueChoiceOption(
                    label="Back to conversation", next_node=self.dialogue_root
                )
            )

        built_options.append(CloseMenuOption(label="Goodbye."))
        self.options = built_options

    # ==========================================================================
    # SPECIAL WRITING JOBS INSPECTION, ACCEPTANCE & TURN-IN
    # ==========================================================================

    def inspect_special_job(
        self,
        job_id: str,
        allow_completed_thanks: bool = False,
    ) -> None:
        """Switches the session into special writing job brief, turn-in, or thank-you mode."""
        job = self.special_job_catalog.get(job_id)
        if job is None:
            self.set_dialogue_node(self.dialogue_root)
            return

        status, _ = self.special_job_catalog.get_job_status(job_id)
        if status == "LOCKED":
            self.set_dialogue_node(self.dialogue_root)
            return
        if status == "COMPLETED" and not allow_completed_thanks:
            self.set_dialogue_node(self.dialogue_root)
            return

        self.active_project_id = None
        self.active_special_job_id = job_id
        self.text_scroll_offset = 0
        self.options_scroll_offset = 0
        self.selected_option_idx = 0

        built_options: List[NPCMenuOption] = []

        if status == "AVAILABLE":
            active_other = self.special_job_catalog.get_active_special_job()
            slot_occupied = active_other is not None and active_other.id != job_id
            built_options.append(
                SpecialJobAcceptOption(
                    job_id=job_id,
                    label="Accept Commission",
                    sublabel=(
                        f"Slot busy ({active_other.title})"
                        if slot_occupied and active_other is not None
                        else f"${job.base_pay:,} • {job.target_words}w"
                    ),
                    enabled=not slot_occupied,
                )
            )
            built_options.append(
                DialogueChoiceOption(
                    label="Back to conversation", next_node=self.dialogue_root
                )
            )
        elif status == "ACCEPTED":
            built_options.append(
                SpecialJobAbandonOption(
                    job_id=job_id,
                    label="Abandon Commission",
                    sublabel="Frees special slot",
                    enabled=True,
                )
            )
            built_options.append(
                DialogueChoiceOption(
                    label="Back to conversation", next_node=self.dialogue_root
                )
            )
        elif status == "READY_TO_TURN_IN":
            saved_rec = (
                self.save_manager.get_special_job_state(job_id)
                if self.save_manager and hasattr(self.save_manager, "get_special_job_state")
                else None
            )
            pending_pay = int((saved_rec or {}).get("pending_payout") or job.base_pay)
            built_options.append(
                SpecialJobTurnInOption(
                    job_id=job_id,
                    label="Turn In & Collect Reward",
                    sublabel=f"+${pending_pay:,}",
                    enabled=True,
                )
            )
            built_options.append(
                DialogueChoiceOption(
                    label="Back to conversation", next_node=self.dialogue_root
                )
            )
        elif status == "COMPLETED":
            built_options.append(
                DialogueChoiceOption(
                    label="Back to conversation", next_node=self.dialogue_root
                )
            )
            built_options.append(CloseMenuOption(label="Goodbye."))

        self.options = built_options

    def accept_special_job(self, job_id: str) -> None:
        """Accepts an NPC special writing job into the player's dedicated special slot."""
        job = self.special_job_catalog.get(job_id)
        if job is None:
            return

        if not self.save_manager or not hasattr(self.save_manager, "accept_special_job"):
            self.status_banner = "Save system unavailable."
            return

        if not self.save_manager.accept_special_job(job_id):
            self.status_banner = "Finish or abandon your active special job first."
            self.inspect_special_job(job_id)
            return

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "SPECIAL_JOB_ACCEPTED",
                job_id=job_id,
                npc_id=self.npc_id,
                title=job.title,
                contract=job.to_contract_dict(),
            )

        self.status_banner = (
            f"Accepted '{job.title}'! Assigned to your PC's Special Commission slot."
        )
        self.inspect_special_job(job_id)

    def turn_in_special_job(self, job_id: str) -> None:
        """Completes a submitted special job, paying out held coins & EXP."""
        job = self.special_job_catalog.get(job_id)
        if job is None:
            return

        if not self.save_manager or not hasattr(self.save_manager, "complete_special_job"):
            self.status_banner = "Save system unavailable."
            return

        result = self.save_manager.complete_special_job(
            job_id=job_id,
            fallback_payout=job.base_pay,
            fallback_exp=job.exp_reward,
            publisher=job.publisher,
            genre=job.genre,
        )
        if not result.get("completed"):
            self.status_banner = "Submit your draft on the PC before turning in."
            self.inspect_special_job(job_id)
            return

        payout = int(result.get("payout", job.base_pay))
        exp_reward = int(result.get("exp_reward", job.exp_reward))
        self.status_banner = (
            f"Commission turned in! Collected +${payout:,} & +{exp_reward} EXP"
        )

        custom_node = self._resolve_special_job_completion_node(job)
        if custom_node is not None:
            self.set_dialogue_node(custom_node)
            return

        self.inspect_special_job(job_id, allow_completed_thanks=True)

    def abandon_special_job(self, job_id: str) -> None:
        """Abandons an active uncompleted special job, freeing the player's dedicated slot."""
        if self.save_manager and hasattr(self.save_manager, "abandon_special_job"):
            self.save_manager.abandon_special_job(job_id)

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "SPECIAL_JOB_ABANDONED",
                job_id=job_id,
                npc_id=self.npc_id,
            )

        self.status_banner = "Commission abandoned. Special slot is now free."
        self.set_dialogue_node(self.dialogue_root)

    # ==========================================================================
    # COMMUNITY PROJECT INSPECTION, ACCEPTANCE & FUNDING
    # ==========================================================================

    def inspect_project(
        self,
        project_id: str,
        allow_completed_thanks: bool = False,
    ) -> None:
        """Switches the session into project inspection, acceptance, donation, or thank-you mode."""
        proj = self.project_catalog.get(project_id)
        if proj is None:
            self.set_dialogue_node(self.dialogue_root)
            return

        status, _ = self.project_catalog.get_project_status(project_id)
        if status == "LOCKED":
            self.set_dialogue_node(self.dialogue_root)
            return
        if status == "COMPLETED" and not allow_completed_thanks:
            self.set_dialogue_node(self.dialogue_root)
            return

        self.active_special_job_id = None
        self.active_project_id = project_id
        self.text_scroll_offset = 0
        self.options_scroll_offset = 0
        self.selected_option_idx = 0

        invested = self.project_catalog.get_invested_amount(project_id)
        balance = self.get_wallet_balance()
        remaining = proj.remaining_cost(invested)

        built_options: List[NPCMenuOption] = []

        if status == "AVAILABLE":
            built_options.append(
                ProjectAcceptOption(
                    project_id=project_id,
                    label="Accept Project",
                    sublabel=f"Goal: ${proj.goal:,}",
                    enabled=True,
                )
            )
            built_options.append(
                DialogueChoiceOption(
                    label="Back to conversation", next_node=self.dialogue_root
                )
            )
        elif status == "COMPLETED":
            built_options.append(
                DialogueChoiceOption(
                    label="Back to conversation", next_node=self.dialogue_root
                )
            )
            built_options.append(CloseMenuOption(label="Goodbye."))
        else:
            for step in proj.donation_steps:
                donate_amt = min(step, remaining)
                if donate_amt > 0:
                    can_afford = balance >= donate_amt
                    built_options.append(
                        ProjectDonateOption(
                            project_id=project_id,
                            amount=donate_amt,
                            goal=proj.goal,
                            label=f"Contribute ${donate_amt:,}",
                            sublabel="" if can_afford else "Insufficient funds",
                            enabled=can_afford,
                        )
                    )
            if remaining > 0 and remaining not in proj.donation_steps:
                can_afford_all = balance >= remaining
                built_options.append(
                    ProjectDonateOption(
                        project_id=project_id,
                        amount=remaining,
                        goal=proj.goal,
                        label=f"Fund Remaining (${remaining:,})",
                        sublabel="" if can_afford_all else "Insufficient funds",
                        enabled=can_afford_all,
                    )
                )
            built_options.append(
                DialogueChoiceOption(
                    label="Back to conversation", next_node=self.dialogue_root
                )
            )

        self.options = built_options

    def accept_project(self, project_id: str) -> None:
        """Explicitly accepts an unlocked project and notifies the terminal tracker."""
        proj = self.project_catalog.get(project_id)
        if proj is None:
            return

        if not self.project_catalog.accept_project(project_id):
            self.status_banner = "Prerequisites not yet met."
            self.set_dialogue_node(self.dialogue_root)
            return

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "PROJECT_ACCEPTED",
                project_id=project_id,
                npc_id=self.npc_id,
                title=proj.title,
            )

        self.status_banner = f"Accepted '{proj.title}'! Now tracked on your terminal."
        self.inspect_project(project_id)

    def donate_to_project(self, project_id: str, amount: int, goal: int) -> None:
        """Deducts wallet funds via SaveManager, persists investment, and emits domain events."""
        if not self.save_manager:
            self.status_banner = "Save system unavailable."
            return

        proj = self.project_catalog.get(project_id)
        effective_goal = proj.goal if proj is not None else goal

        balance = self.get_wallet_balance()
        if amount <= 0 or balance < amount:
            self.status_banner = "Not enough funds in wallet."
            return

        prev_invested = self.project_catalog.get_invested_amount(project_id)
        new_total = prev_invested + amount
        completed = new_total >= effective_goal

        # SaveManager.invest_in_project() atomically calls deduct_funds(amount)
        if hasattr(self.save_manager, "invest_in_project"):
            if not self.save_manager.invest_in_project(
                project_id, amount, mark_completed=completed
            ):
                self.status_banner = "Not enough funds in wallet."
                return
        elif hasattr(self.save_manager, "deduct_funds"):
            if not self.save_manager.deduct_funds(amount):
                self.status_banner = "Not enough funds in wallet."
                return

        if self.event_bus and hasattr(self.event_bus, "emit"):
            self.event_bus.emit(
                "PROJECT_INVESTED",
                project_id=project_id,
                amount=amount,
                total_invested=new_total,
                goal=effective_goal,
                completed=completed,
            )
            if completed:
                event_payload = {
                    "project_id": project_id,
                    "title": proj.title if proj else project_id,
                    "perk_type": proj.perk_type if proj else "",
                    "perk_value": proj.perk_value if proj else 0.0,
                }
                self.event_bus.emit("COMMUNITY_PROJECT_COMPLETED", **event_payload)
                self.event_bus.emit("PROJECT_COMPLETED", **event_payload)

        if completed:
            if proj and proj.perk_name:
                self.status_banner = f"Project completed! Unlocked: {proj.perk_name}"
            else:
                self.status_banner = f"Project completed! (+${amount:,})"

            # Enter the sponsor NPC's thank-you branch; once the player exits
            # back to dialogue_root, this completed project will be omitted.
            if proj is not None:
                custom_node = self._resolve_completion_node(proj)
                if custom_node is not None:
                    self.set_dialogue_node(custom_node)
                    return

            self.inspect_project(project_id, allow_completed_thanks=True)
            return

        self.status_banner = f"Contributed ${amount:,} toward project!"
        self.inspect_project(project_id)