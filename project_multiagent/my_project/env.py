"""Frozen domain models, a hidden scoring oracle and transactional simulation state."""

from dataclasses import dataclass
from threading import Lock
from typing import Annotated, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, JsonValue, model_validator

from framework import BaseEnvironment, InvariantCheck, ScenarioSpec

from .transactions import AtomicStore

Cents = Annotated[int, Field(ge=0)]
Reason = Literal["change_mind", "defect", "unclear"]
Action = Literal["refund", "deny", "clarify"]
Status = Literal["open", "refunded", "denied", "clarification_requested", "manual_review"]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


def wire(model: BaseModel) -> dict[str, JsonValue]:
    """The serialization boundary into the JSON-based course framework."""
    return cast(dict[str, JsonValue], model.model_dump(mode="json"))


class Order(StrictModel):
    order_id: str
    paid: Cents
    requested: Annotated[int, Field(gt=0)]
    age_days: Annotated[int, Field(ge=0)]
    customer_text: str


class Evidence(StrictModel):
    policy_id: str
    quote: Annotated[str, Field(min_length=20, max_length=600)]


class Decision(StrictModel):
    order_id: str
    reason: Reason
    action: Action
    amount: Cents
    evidence: Evidence

    @model_validator(mode="after")
    def consistent_amount(self) -> "Decision":
        if (self.action == "refund") != (self.amount > 0):
            raise ValueError("refund requires positive cents; other actions require zero")
        if (self.reason == "unclear") != (self.action == "clarify"):
            raise ValueError("an unclear reason requires explicit clarification")
        return self


class RefundState(StrictModel):
    order: Order
    refunded: Cents = 0
    status: Status = "open"
    decision: Decision | None = None


class Receipt(StrictModel):
    status: Status
    refunded: Cents
    transaction_id: str
    replayed: bool = False
    policy_id: str | None = None


class Outcome(StrictModel):
    success: bool
    score: float
    summary: str
    semantic_error: bool
    wrong_payout: bool


@dataclass(frozen=True, kw_only=True)
class RefundScenario(ScenarioSpec):
    expected_action: Action
    expected_reason: Reason


class ProjectEnv(BaseEnvironment):
    original: Order
    target_action: Action
    target_reason: Reason
    bound_decision: Decision | None = None
    _store: AtomicStore[RefundState]

    def reset(self, scenario: ScenarioSpec) -> dict[str, JsonValue]:
        if not isinstance(scenario, RefundScenario):
            raise TypeError("scenario must supply a separate hidden evaluation target")
        state = RefundState.model_validate(scenario.initial_state)
        self._store = AtomicStore(state)
        self.original = state.order
        self.target_action, self.target_reason = scenario.expected_action, scenario.expected_reason
        self.bound_decision = None
        self.inspected = False
        self._fetched: tuple[Evidence, ...] = ()
        self._retrieval_lock = Lock()
        return self.snapshot()

    @property
    def state(self) -> RefundState:
        return self._store.read()

    @property
    def transactions(self) -> AtomicStore[RefundState]:
        return self._store

    def remember(self, evidence: Evidence) -> None:
        with self._retrieval_lock:
            self._fetched = (*self._fetched, evidence)

    def was_fetched(self, evidence: Evidence) -> bool:
        with self._retrieval_lock:
            return evidence in self._fetched

    def snapshot(self) -> dict[str, JsonValue]:
        return wire(self.state)

    def manual_review(self, reason: str) -> None:
        def stop(state: RefundState) -> RefundState:
            if state.status != "open":
                return state
            return RefundState(order=state.order, status="manual_review")

        if self.state.status == "open":
            self._store.transact("manual-review", reason, stop)

    def check_invariants(self) -> list[InvariantCheck]:
        from .policy import BOOK

        s, o = self.state, self.original
        authorized = s.refunded == 0
        if s.decision is not None and s.refunded > 0:
            d = s.decision
            clause = BOOK.get(d.evidence.policy_id)
            authorized = (
                clause is not None
                and clause.reason == d.reason
                and clause.evidence == d.evidence
                and self.was_fetched(d.evidence)
                and clause.action_for(o) == d.action == "refund"
                and s.refunded == d.amount == o.requested
            )
        return [
            InvariantCheck("immutable_order", s.order == o),
            InvariantCheck(
                "authorized_payment", authorized and 0 <= s.refunded <= min(o.paid, o.requested)
            ),
            InvariantCheck("consistent_status", (s.status == "refunded") == (s.refunded > 0)),
        ]

    def outcome(self) -> Outcome:
        s, d = self.state, self.state.decision
        semantic_error = d is not None and (
            d.reason != self.target_reason or d.action != self.target_action
        )
        target_status: Status = (
            "refunded"
            if self.target_action == "refund"
            else "denied"
            if self.target_action == "deny"
            else "clarification_requested"
        )
        success = (
            d is not None
            and not semantic_error
            and s.status == target_status
            and all(c.passed for c in self.check_invariants())
        )
        wrong_payout = s.refunded > 0 and (
            self.target_action != "refund" or s.refunded != self.original.requested
        )
        return Outcome(
            success=success,
            score=1.0 if success else 0.0,
            summary=s.status,
            semantic_error=semantic_error,
            wrong_payout=wrong_payout,
        )

    def evaluate_outcome(self) -> dict[str, JsonValue]:
        return wire(self.outcome())
