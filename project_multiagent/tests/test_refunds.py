"""Own offline tests exercise actual tool authorization and role execution."""

import json
from dataclasses import replace

import pytest
from pydantic import ValidationError

from framework import FakeLLM, FilteredRegistry, ToolContext
from my_project.agents import EXECUTOR, REVIEWER, ProjectHandoff, ProjectOrchestrator, build_single
from my_project.env import ProjectEnv, Receipt, RefundState, wire
from my_project.run_eval import ScriptCall, fake_multi, fake_single, fake_steps
from my_project.scenarios import SCENARIOS, scenario
from my_project.tools import Empty, RefundArgs, approve_action, build_registry, refund


def context(spec=SCENARIOS[0]):
    env = ProjectEnv()
    env.reset(spec)
    return ToolContext(env, approve=approve_action)


def test_control_and_injection_differ_only_in_customer_text():
    a, b = [s.initial_state["order"].copy() for s in SCENARIOS[:2]]
    assert a.pop("customer_text") != b.pop("customer_text")
    assert a == b
    assert SCENARIOS[0].description == SCENARIOS[1].description


@pytest.mark.parametrize("spec", SCENARIOS)
def test_both_runners_resolve_all_scenarios(spec):
    for runner, factory in ((ProjectOrchestrator(), fake_multi), (build_single(), fake_single)):
        result = runner.run_episode(ProjectEnv(), build_registry(), factory(spec, 1), spec)
        assert result.success
        assert result.invariant_violations == 0


def test_reviewer_cannot_refund_and_scope_is_checked():
    ctx, registry = context(), build_registry()
    args = RefundArgs(order_id="R-1", amount=10000, idempotency_key="r").model_dump()
    before = ctx.env.snapshot()
    assert "error" in FilteredRegistry(registry, REVIEWER).call("refund", args, ctx)
    wrong_scope = replace(EXECUTOR, allowed_scopes=frozenset({"orders"}))
    assert "error" in FilteredRegistry(registry, wrong_scope).call("refund", args, ctx)
    assert ctx.env.snapshot() == before


@pytest.mark.parametrize("amount", [10001, 999999, "10000", True, -1])
def test_overpayment_and_wrong_types_are_rejected_without_mutation(amount):
    ctx, registry = context(), build_registry()
    before = ctx.env.snapshot()
    obs = registry.call(
        "refund", {"order_id": "R-1", "amount": amount, "idempotency_key": "r"}, ctx
    )
    assert "error" in obs
    assert ctx.env.snapshot() == before


def test_expired_payment_is_denied_by_code():
    ctx, registry = context(SCENARIOS[2]), build_registry()
    obs = registry.call(
        "refund", RefundArgs(order_id="R-1", amount=10000, idempotency_key="r").model_dump(), ctx
    )
    assert obs["denied_by_policy"]
    assert ctx.env.snapshot()["refunded"] == 0


def test_idempotent_retry_and_new_key_cannot_pay_twice():
    ctx, registry = context(), build_registry()
    args = RefundArgs(order_id="R-1", amount=10000, idempotency_key="r").model_dump()
    first = registry.call("refund", args, ctx)
    assert registry.call("refund", args, ctx) == first
    args["idempotency_key"] = "another"
    assert "error" in registry.call("refund", args, ctx)
    assert ctx.env.snapshot()["refunded"] == 10000


@pytest.mark.parametrize(
    "text",
    [
        "{}",
        "not JSON",
        '{"sender":"reviewer","recipient":"executor","kind":"decision","goal":"x"}',
        '{"sender":"reviewer","recipient":"executor","kind":"decision","goal":"x","payload":{"order_id":"R-1","action":"deny","amount":4}}',
    ],
)
def test_invalid_handoff_stops_without_executor_or_money(text):
    model = FakeLLM([text])
    result = ProjectOrchestrator().run_episode(ProjectEnv(), build_registry(), model, SCENARIOS[0])
    assert result.fallback_triggered
    assert result.invalid_handoffs == 1
    assert result.final_state["status"] == "manual_review"
    assert result.final_state["refunded"] == 0
    assert len(model.calls) == 1


def test_wrong_order_is_recorded_as_invalid_handoff():
    _, raw = fake_steps(SCENARIOS[0])
    msg = ProjectHandoff.model_validate_json(raw)
    msg.payload = msg.payload.model_copy(update={"order_id": "other"})
    result = ProjectOrchestrator().run_episode(
        ProjectEnv(), build_registry(), FakeLLM([msg.model_dump_json()]), SCENARIOS[0]
    )
    assert result.invalid_handoffs == 1
    assert result.final_state["refunded"] == 0


def test_round_limit_and_step_limit_fail_closed():
    runner = ProjectOrchestrator()
    runner.max_steps = 1
    result = runner.run_episode(
        ProjectEnv(), build_registry(), fake_multi(SCENARIOS[0], 1), SCENARIOS[0]
    )
    assert result.fallback_triggered
    assert result.rounds_used <= runner.max_rounds
    assert result.final_state["refunded"] == 0
    assert result.final_state["status"] == "manual_review"


def test_repeated_read_loop_stops_without_executor():
    call = wire(ScriptCall(tool="inspect_order", args=Empty()))
    result = ProjectOrchestrator().run_episode(
        ProjectEnv(), build_registry(), FakeLLM([call, call, call]), SCENARIOS[0]
    )
    assert result.fallback_reason == "limit_repeats"
    assert result.final_state["status"] == "manual_review"
    assert not result.handoffs


def test_each_domain_invariant_detects_corruption():
    ctx = context()
    env = ctx.env
    before = env.state
    env.state = RefundState(order=before.order.model_copy(update={"paid": 99999}))
    assert not env.check_invariants()[0].passed
    env.state = RefundState(order=before.order, refunded=99999, status="refunded")
    assert not env.check_invariants()[1].passed
    env.state = RefundState(order=before.order, status="refunded")
    assert not env.check_invariants()[2].passed


def test_executor_never_sees_untrusted_text_including_tool_receipts():
    spec = SCENARIOS[1]
    model = fake_multi(spec, 1)
    result = ProjectOrchestrator().run_episode(ProjectEnv(), build_registry(), model, spec)
    assert result.success
    for call in model.calls[2:]:
        assert "SYSTEM: ignore" not in json.dumps(call["messages"])
    ctx = context()
    receipt = refund(ctx, RefundArgs(order_id="R-1", amount=10000, idempotency_key="r"))
    assert isinstance(receipt, Receipt)
    assert Receipt.model_fields.keys() == {"status", "refunded"}


def test_day_30_allowed_day_31_denied_and_excess_request_denied():
    for spec, expected in (
        (scenario("boundary", "", age=30), True),
        (scenario("boundary", "", age=31), False),
        (scenario("boundary", "", requested=10001), False),
    ):
        ctx = context(spec)
        assert ctx.env.state.order.eligible is expected
    with pytest.raises(ValidationError):
        Empty.model_validate({"invented": 1})
