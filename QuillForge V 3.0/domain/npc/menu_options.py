"""Polymorphic command objects for interactive choices inside an NPC session."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Dict, Optional

__all__ = [
    "NPCMenuOption",
    "DialogueChoiceOption",
    "ProjectInspectOption",
    "ProjectAcceptOption",
    "ProjectDonateOption",
    "SpecialJobInspectOption",
    "SpecialJobAcceptOption",
    "SpecialJobTurnInOption",
    "SpecialJobAbandonOption",
    "CustomActionOption",
    "CloseMenuOption",
]


class NPCMenuOption(ABC):
    """Abstract base command for interactive choices inside the NPC modal."""

    def __init__(self, label: str, sublabel: str = "", enabled: bool = True) -> None:
        self.label = label
        self.sublabel = sublabel
        self.enabled = enabled

    @abstractmethod
    def execute(self, session: Any) -> None:
        """Executes the option's behavior against the active NPC session."""


class DialogueChoiceOption(NPCMenuOption):
    """Transitions the NPC dialogue state to a target node (or closes if terminal)."""

    def __init__(
        self, label: str, next_node: Optional[str] = None, sublabel: str = ""
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=True)
        self.next_node = next_node

    def execute(self, session: Any) -> None:
        if not self.next_node or self.next_node.lower() in ("close", "exit", "end"):
            session.close()
            return
        session.set_dialogue_node(self.next_node)


class ProjectInspectOption(NPCMenuOption):
    """Switches the session to inspect a community project's details, lock status, or funding."""

    def __init__(
        self, project_id: str, label: str, sublabel: str = "", enabled: bool = True
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=enabled)
        self.project_id = project_id

    def execute(self, session: Any) -> None:
        session.inspect_project(self.project_id)


class ProjectAcceptOption(NPCMenuOption):
    """Explicitly accepts an unlocked community project so it tracks on the terminal."""

    def __init__(
        self,
        project_id: str,
        label: str = "Accept Project",
        sublabel: str = "",
        enabled: bool = True,
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=enabled)
        self.project_id = project_id

    def execute(self, session: Any) -> None:
        if not self.enabled:
            return
        session.accept_project(self.project_id)


class ProjectDonateOption(NPCMenuOption):
    """Contributes funds from the player's wallet toward an accepted community project."""

    def __init__(
        self,
        project_id: str,
        amount: int,
        goal: int,
        label: str,
        sublabel: str = "",
        enabled: bool = True,
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=enabled)
        self.project_id = project_id
        self.amount = max(0, int(amount))
        self.goal = max(1, int(goal))

    def execute(self, session: Any) -> None:
        if not self.enabled or self.amount <= 0:
            return
        session.donate_to_project(self.project_id, self.amount, self.goal)


class SpecialJobInspectOption(NPCMenuOption):
    """Switches the session to inspect an NPC special writing job brief or turn-in status."""

    def __init__(
        self, job_id: str, label: str, sublabel: str = "", enabled: bool = True
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=enabled)
        self.job_id = job_id

    def execute(self, session: Any) -> None:
        session.inspect_special_job(self.job_id)


class SpecialJobAcceptOption(NPCMenuOption):
    """Accepts an unlocked NPC special writing job into the dedicated special slot."""

    def __init__(
        self,
        job_id: str,
        label: str = "Accept Commission",
        sublabel: str = "",
        enabled: bool = True,
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=enabled)
        self.job_id = job_id

    def execute(self, session: Any) -> None:
        if not self.enabled:
            return
        session.accept_special_job(self.job_id)


class SpecialJobTurnInOption(NPCMenuOption):
    """Turns in a completed special writing job to collect held coin and EXP rewards."""

    def __init__(
        self,
        job_id: str,
        label: str = "Turn In & Collect Reward",
        sublabel: str = "",
        enabled: bool = True,
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=enabled)
        self.job_id = job_id

    def execute(self, session: Any) -> None:
        if not self.enabled:
            return
        session.turn_in_special_job(self.job_id)


class SpecialJobAbandonOption(NPCMenuOption):
    """Abandons an active unsubmitted special writing job to free the dedicated slot."""

    def __init__(
        self,
        job_id: str,
        label: str = "Abandon Commission",
        sublabel: str = "",
        enabled: bool = True,
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=enabled)
        self.job_id = job_id

    def execute(self, session: Any) -> None:
        if not self.enabled:
            return
        session.abandon_special_job(self.job_id)


class CustomActionOption(NPCMenuOption):
    """Dispatches a custom JSON-defined domain action over EventBus."""

    def __init__(
        self,
        label: str,
        action: str,
        payload: Optional[Dict[str, Any]] = None,
        close_on_select: bool = True,
        sublabel: str = "",
    ) -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=True)
        self.action = action
        self.payload = dict(payload) if payload else {}
        self.close_on_select = close_on_select

    def execute(self, session: Any) -> None:
        if session.event_bus and self.action:
            session.event_bus.emit(
                self.action.upper(),
                npc_id=session.npc_id,
                **self.payload,
            )
        if self.close_on_select:
            session.close()


class CloseMenuOption(NPCMenuOption):
    """Closes the active NPC interaction modal."""

    def __init__(self, label: str = "Goodbye.", sublabel: str = "") -> None:
        super().__init__(label=label, sublabel=sublabel, enabled=True)

    def execute(self, session: Any) -> None:
        session.close()