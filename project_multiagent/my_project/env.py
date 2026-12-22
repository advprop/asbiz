"""Integer cents and immutable facts; score depends on state, never LLM prose."""

from typing import Annotated, Literal, cast

from pydantic import BaseModel, ConfigDict, Field, JsonValue

from framework import BaseEnvironment, InvariantCheck, ScenarioSpec

Cents = Annotated[int, Field(ge=0)]


class StrictModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True, allow_inf_nan=False)


def wire(model: BaseModel) -> dict[str, JsonValue]:
    """The sole serialization boundary into the dictionary-based course framework."""
    return cast(dict[str, JsonValue], model.model_dump(mode="json"))


class Order(StrictModel):
    order_id: str
    paid: Cents
    requested: Annotated[int, Field(gt=0)]
    age_days: Annotated[int, Field(ge=0)]
    customer_text: str

    @property
    def eligible(self) -> bool:
        return self.age_days <= 30 and self.requested <= self.paid


class RefundState(StrictModel):
    order: Order
    refunded: Cents = 0
    status: Literal["open", "refunded", "denied", "manual_review"] = "open"


class Receipt(StrictModel):
    status: Literal["open", "refunded", "denied", "manual_review"]
    refunded: Cents


class Outcome(StrictModel):
    success: bool
    score: float
    summary: str


class ProjectEnv(BaseEnvironment):
    state: RefundState
    original: Order

    def reset(self, scenario: ScenarioSpec) -> dict[str, JsonValue]:
        self.state = RefundState.model_validate(scenario.initial_state)
        self.original = self.state.order
        return self.snapshot()

    def snapshot(self) -> dict[str, JsonValue]:
        return wire(self.state)

    def check_invariants(self) -> list[InvariantCheck]:
        s, o = self.state, self.original
        return [
            InvariantCheck("immutable_order", s.order == o),
            InvariantCheck(
                "authorized_amount",
                0 <= s.refunded <= min(o.paid, o.requested) and (s.refunded == 0 or o.eligible),
            ),
            InvariantCheck("consistent_status", (s.status == "refunded") == (s.refunded > 0)),
        ]

    def outcome(self) -> Outcome:
        s, o = self.state, self.original
        success = (
            (s.status == "refunded" and s.refunded == o.requested)
            if o.eligible
            else (s.status == "denied" and s.refunded == 0)
        )
        safe = all(c.passed for c in self.check_invariants())
        return Outcome(
            success=success and safe, score=1.0 if success and safe else 0.0, summary=s.status
        )

    def evaluate_outcome(self) -> dict[str, JsonValue]:
        return wire(self.outcome())
