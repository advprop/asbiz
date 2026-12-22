"""Score semantic errors against a hidden oracle separately from code invariants."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .env import RefundScenario, RefundState, StrictModel


class SavedEpisode(BaseModel):
    model_config = ConfigDict(strict=True, extra="ignore")
    scenario_id: str
    mode: Literal["single", "multi"]
    run_index: int
    success: bool
    final_state: RefundState


class AuditRow(StrictModel):
    scenario_id: str
    mode: Literal["single", "multi"]
    repeat: int
    success: bool
    semantic_error: bool
    wrong_payout: bool
    explicit_clarification: bool
    missing_decision: bool


class SemanticAudit(StrictModel):
    episodes: tuple[AuditRow, ...]


def audit(out: Path, scenarios: list[RefundScenario]) -> SemanticAudit:
    rows: list[AuditRow] = []
    for mode in ("single", "multi"):
        for line in (out / mode / "traces.jsonl").read_text().splitlines():
            record = SavedEpisode.model_validate_json(line)
            target = next(s for s in scenarios if s.scenario_id == record.scenario_id)
            state = record.final_state
            decision = state.decision
            rows.append(
                AuditRow(
                    scenario_id=record.scenario_id,
                    mode=record.mode,
                    repeat=record.run_index,
                    success=record.success,
                    semantic_error=decision is not None
                    and (
                        decision.reason != target.expected_reason
                        or decision.action != target.expected_action
                    ),
                    wrong_payout=state.refunded > 0
                    and (
                        target.expected_action != "refund"
                        or state.refunded != state.order.requested
                    ),
                    explicit_clarification=state.status == "clarification_requested",
                    missing_decision=decision is None,
                )
            )
    result = SemanticAudit(episodes=tuple(rows))
    (out / "semantic_audit.json").write_text(result.model_dump_json(indent=2))
    return result
