"""Retro parchment modal card displaying manuscript evaluation results and payout."""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import pygame

from domain.evaluation import SimulatedJudge
from ui_core.base_modal import MODAL_THEME_PARCHMENT, BaseModal
from ui_core.button import BTN_PRIMARY, PillButton
from ui_core.font_cache import get_font_cache, wrap_text
from ui_core.frame_context import ColorRGB, FrameContext

__all__ = ["EvaluationModal"]


class EvaluationModal(BaseModal):
    """Retro parchment modal card displaying manuscript evaluation feedback."""

    def __init__(
        self,
        event_bus: Any,
        text: str,
        contract: Dict[str, Any],
        judge: Optional[SimulatedJudge] = None,
        save_manager: Optional[Any] = None,
    ) -> None:
        self.text = text
        self.contract = contract
        self.is_special = bool(contract.get("is_special_job"))

        if judge is not None:
            if save_manager is not None and getattr(judge, "save_manager", None) is None:
                judge.set_save_manager(save_manager)
            active_judge = judge
        else:
            active_judge = SimulatedJudge(save_manager)

        result = active_judge.evaluate_detailed(text, contract)
        self.payout = result.payout
        self.grade = result.grade
        self.feedback = result.feedback
        self.streak_days = result.streak_days
        self.streak_multiplier = result.streak_multiplier

        self.word_count = len([w for w in text.strip().split() if w])
        self.target_words = contract.get("words", contract.get("min_words", 300))
        self.publisher = contract.get("publisher", "Pulp")
        self.npc_name = str(
            contract.get("npc_name") or contract.get("publisher") or "Client"
        )

        # Centered within 320x180 CRT glass (x: 28..292, y: 24..156)
        box_rect = pygame.Rect(42, 31, 236, 118)
        self.btn_rect = pygame.Rect(122, 127, 76, 16)
        if self.is_special:
            sub_str = f"Client: {self.npc_name} | Target: {self.target_words}w"
        else:
            sub_str = f"Publisher: {self.publisher} | Target: {self.target_words}w"

        super().__init__(
            event_bus=event_bus,
            box_rect=box_rect,
            title="MANUSCRIPT EVALUATION",
            dismiss_event="EVALUATION_DISMISSED",
            theme=MODAL_THEME_PARCHMENT,
            divider_offset_y=25.0,
            subtitle=sub_str,
            subtitle_offset_y=15.5,
            close_on_escape=True,
        )

        self.buttons = [
            PillButton(
                rect=self.btn_rect,
                label="CONTINUE",
                on_click=self.dismiss,
                style=BTN_PRIMARY,
            )
        ]

    def dismiss(self) -> None:
        """Emits ``EVALUATION_DISMISSED`` event with payout and grade to return to terminal."""
        self.emit("EVALUATION_DISMISSED", payout=self.payout, grade=self.grade)

    def _on_event(
        self, event: pygame.event.Event, virtual_mouse_pos: Tuple[int, int]
    ) -> bool:
        """Allows Enter or Spacebar to acknowledge and dismiss the evaluation card."""
        if event.type == pygame.KEYDOWN and event.key in (
            pygame.K_RETURN,
            pygame.K_KP_ENTER,
            pygame.K_SPACE,
        ):
            self.dismiss()
            return True
        return False

    def _draw_content(self, frame: FrameContext, box_s: pygame.Rect) -> None:
        """Renders grade badge, word count, payout/turn-in status, and wrapped feedback."""
        target = frame.target
        fonts = get_font_cache()
        title_font = fonts.get("heading", frame)
        bold_font = fonts.get("bold", frame)
        body_font = fonts.get("body", frame)

        pad_x = frame.sw(8)
        left_x = box_s.x + pad_x
        right_x = box_s.right - pad_x
        max_inner_w = box_s.width - (pad_x * 2)

        # Grade Badge & Word Count
        if self.grade == "S":
            grade_color: ColorRGB = (205, 145, 15)
        elif self.grade in ("A", "B"):
            grade_color = (46, 125, 50)
        else:
            grade_color = (180, 40, 40)

        grade_y = box_s.y + frame.sh(28.5)
        grade_surf = title_font.render(
            f"GRADE: {self.grade}", frame.antialias, grade_color
        )
        target.blit(grade_surf, (left_x, grade_y))

        wc_surf = bold_font.render(
            f"Words: {self.word_count}/{self.target_words}w",
            frame.antialias,
            (50, 60, 70),
        )
        target.blit(wc_surf, (right_x - wc_surf.get_width(), grade_y))

        # Payout / NPC Turn-In Status Line
        if self.is_special:
            if self.payout > 0:
                pay_str = f"APPROVED! Turn in to {self.npc_name} (${self.payout})"
                pay_color: ColorRGB = (155, 92, 10)
            else:
                pay_str = "REJECTED — Revise & Resubmit"
                pay_color = (180, 40, 40)
        else:
            pay_str = (
                f"Payout: +${self.payout}"
                if self.payout > 0
                else "Payout: $0 (REJECTED)"
            )
            pay_color = (15, 85, 30) if self.payout > 0 else (180, 40, 40)

        pay_surf = bold_font.render(pay_str, frame.antialias, pay_color)
        target.blit(pay_surf, (left_x, box_s.y + frame.sh(39.0)))

        # Feedback Narrative, Town Perks, & Daily Streak Wrapping (up to 4 lines)
        wrapped_entries: List[Tuple[str, ColorRGB]] = []
        for paragraph in str(self.feedback or "").splitlines():
            clean_para = paragraph.strip()
            if not clean_para:
                continue
            if clean_para.startswith("[Town Perks:"):
                line_color: ColorRGB = (25, 105, 45)
            elif clean_para.startswith("[Daily Streak:"):
                line_color = (165, 95, 10)
            else:
                line_color = (40, 45, 50)
            for wrapped_line in wrap_text(clean_para, body_font, max_inner_w):
                wrapped_entries.append((wrapped_line, line_color))

        line_h = body_font.get_linesize()
        fb_y = box_s.y + frame.sh(51.0)
        for line, color in wrapped_entries[:4]:
            line_surf = body_font.render(line, frame.antialias, color)
            target.blit(line_surf, (left_x, fb_y))
            fb_y += line_h