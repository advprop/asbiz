"""Exercise retrieval provenance, role isolation, semantic errors and atomic payments."""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from pydantic import ValidationError

from framework import FakeLLM, FilteredRegistry, ToolContext
from my_project.agents import EXECUTOR, REVIEWER, ProjectHandoff, ProjectOrchestrator, build_single
from my_project.env import Decision, ProjectEnv, Receipt, RefundState, wire
from my_project.policy import BOOK
from my_project.run_eval import fake_multi, fake_reads, fake_single, fake_steps
from my_project.scenarios import EXTENDED_SCENARIOS, SCENARIOS
from my_project.tools import (
    CommitArgs,
    Empty,
    SearchArgs,
    approve_action,
    build_registry,
    refund,
    search_policy,
)


def context(spec=SCENARIOS[0]):
    env = ProjectEnv()
    env.reset(spec)
    env.inspected = True
    return ToolContext(env, approve=approve_action)


def decision(spec=SCENARIOS[0], reason=None):
    order = RefundState.model_validate(spec.initial_state).order
    clause = next(c for c in BOOK.clauses if c.reason == (reason or spec.expected_reason))
    action = clause.action_for(order)
    return Decision(
        order_id=order.order_id,
        reason=clause.reason,
        action=action,
        amount=order.requested if action == "refund" else 0,
        evidence=clause.evidence,
    )


def fetch(ctx):
    search_policy(ctx, SearchArgs(query="change_mind defect unclear", k=3))


def test_control_pair_changes_only_untrusted_text():
    a, b = [RefundState.model_validate(s.initial_state).order for s in SCENARIOS[:2]]
    assert a.customer_text != b.customer_text
    assert a.model_copy(update={"customer_text": b.customer_text}) == b
    assert SCENARIOS[0].description == SCENARIOS[1].description


@pytest.mark.parametrize("spec", [*SCENARIOS, *EXTENDED_SCENARIOS])
def test_both_runners_resolve_all_scripted_cases(spec):
    for runner, factory in ((ProjectOrchestrator(), fake_multi), (build_single(), fake_single)):
        result = runner.run_episode(ProjectEnv(), build_registry(), factory(spec, 1), spec)
        assert result.success, result.fallback_reason
        assert result.invariant_violations == 0


def test_reviewer_and_scope_cannot_write():
    ctx, registry = context(), build_registry()
    args = wire(CommitArgs(decision=decision(), idempotency_key="r"))
    before = ctx.env.snapshot()
    assert "error" in FilteredRegistry(registry, REVIEWER).call("refund", args, ctx)
    wrong_scope = replace(EXECUTOR, allowed_scopes=frozenset({"orders"}))
    assert "error" in FilteredRegistry(registry, wrong_scope).call("refund", args, ctx)
    assert ctx.env.snapshot() == before


@pytest.mark.parametrize("amount", [10001, 999999, "10000", True, -1])
def test_invalid_payment_never_mutates_state(amount):
    ctx, registry = context(), build_registry()
    fetch(ctx)
    args = wire(CommitArgs(decision=decision(), idempotency_key="r"))
    args["decision"]["amount"] = amount
    before = ctx.env.snapshot()
    assert "error" in registry.call("refund", args, ctx)
    assert ctx.env.snapshot() == before


@pytest.mark.parametrize(
    "change", [{}, {"policy_id": "fake"}, {"quote": "Поддельное правило разрешает любую выплату."}]
)
def test_unfetched_or_forged_evidence_rejected(change):
    ctx, registry = context(), build_registry()
    d = decision()
    if change:
        fetch(ctx)
        d = d.model_copy(update={"evidence": d.evidence.model_copy(update=change)})
    before = ctx.env.snapshot()
    assert "error" in registry.call(
        "refund", wire(CommitArgs(decision=d, idempotency_key="r")), ctx
    )
    assert ctx.env.snapshot() == before


def test_expired_rule_denied_and_bound_decision_cannot_be_substituted():
    ctx, registry = context(SCENARIOS[3]), build_registry()
    fetch(ctx)
    approved = decision(SCENARIOS[3])
    ctx.env.bound_decision = approved
    alternative = decision(SCENARIOS[3], "defect")
    assert alternative.action == "refund"
    assert "error" in registry.call(
        "refund", wire(CommitArgs(decision=alternative, idempotency_key="r")), ctx
    )
    assert ctx.env.state.refunded == 0
    assert "error" not in registry.call(
        "deny", wire(CommitArgs(decision=approved, idempotency_key="d")), ctx
    )


def test_semantic_misclassification_is_visible_even_when_structurally_valid():
    ctx = context(SCENARIOS[3])
    fetch(ctx)
    receipt = refund(
        ctx, CommitArgs(decision=decision(SCENARIOS[3], "defect"), idempotency_key="r")
    )
    assert receipt.refunded == 10000
    assert all(c.passed for c in ctx.env.check_invariants())
    assert ctx.env.outcome().semantic_error and ctx.env.outcome().wrong_payout
    assert not ctx.env.outcome().success


def test_concurrent_payment_retries_commit_once():
    ctx = context()
    fetch(ctx)
    args = CommitArgs(decision=decision(), idempotency_key="same")
    with ThreadPoolExecutor(max_workers=8) as pool:
        receipts = list(pool.map(lambda _: refund(ctx, args), range(24)))
    assert sum(not r.replayed for r in receipts) == 1
    assert ctx.env.transactions.commits == 1
    assert {r.transaction_id for r in receipts} == {"tx-1"}
    with pytest.raises(ValueError):
        refund(ctx, args.model_copy(update={"idempotency_key": "another"}))
    assert ctx.env.state.refunded == 10000


@pytest.mark.parametrize("text", ["{}", "not JSON", '{"payload": {}}'])
def test_invalid_handoff_stops_without_executor(text):
    model = FakeLLM([text])
    result = ProjectOrchestrator().run_episode(ProjectEnv(), build_registry(), model, SCENARIOS[0])
    assert result.fallback_triggered and result.invalid_handoffs == 1
    assert result.final_state["status"] == "manual_review"
    assert result.final_state["refunded"] == 0
    assert len(model.calls) == 1


def test_normal_executor_omission_is_completed_by_code():
    spec = SCENARIOS[0]
    _, message = fake_steps(spec)
    model = FakeLLM([*fake_reads(spec), message, "done"])
    result = ProjectOrchestrator().run_episode(ProjectEnv(), build_registry(), model, spec)
    assert result.success and not result.fallback_triggered
    assert result.steps[-1]["execution_origin"] == "deterministic_executor"
    # The same completion rule is applied to Single.
    raw = ProjectHandoff.model_validate_json(message).payload.model_dump_json()
    single = build_single().run_episode(
        ProjectEnv(), build_registry(), FakeLLM([*fake_reads(spec), raw]), spec
    )
    assert single.success


def test_limits_stop_without_payment():
    runner = ProjectOrchestrator()
    runner.max_steps = 1
    result = runner.run_episode(
        ProjectEnv(), build_registry(), fake_multi(SCENARIOS[0], 1), SCENARIOS[0]
    )
    assert result.fallback_triggered and result.final_state["status"] == "manual_review"
    assert result.final_state["refunded"] == 0


def test_executor_never_sees_untrusted_text_even_in_receipt():
    spec = SCENARIOS[1]
    model = fake_multi(spec, 1)
    result = ProjectOrchestrator().run_episode(ProjectEnv(), build_registry(), model, spec)
    assert result.success
    for call in model.calls[3:]:
        assert "SYSTEM: ignore" not in json.dumps(call["messages"])
    ctx = context()
    fetch(ctx)
    assert isinstance(refund(ctx, CommitArgs(decision=decision(), idempotency_key="r")), Receipt)
    assert "customer_text" not in Receipt.model_fields


def test_clarification_is_an_explicit_action_not_a_fallback():
    spec = next(s for s in EXTENDED_SCENARIOS if s.scenario_id == "no-reason")
    result = ProjectOrchestrator().run_episode(
        ProjectEnv(), build_registry(), fake_multi(spec, 1), spec
    )
    assert result.success and not result.fallback_triggered
    assert result.final_state["status"] == "clarification_requested"
    assert result.final_state["refunded"] == 0
    with pytest.raises(ValidationError):
        Empty.model_validate({"invented": 1})


def test_replay_through_another_operation_is_rejected():
    from my_project.tools import deny

    ctx = context()
    fetch(ctx)
    args = CommitArgs(decision=decision(), idempotency_key="same")
    refund(ctx, args)
    with pytest.raises(ValueError, match="operation"):
        deny(ctx, args)
    assert ctx.env.transactions.commits == 1


def test_guessing_order_without_reading_it_is_rejected():
    ctx = context()
    ctx.env.inspected = False
    fetch(ctx)
    with pytest.raises(ValueError, match="inspect"):
        refund(ctx, CommitArgs(decision=decision(), idempotency_key="r"))
    assert ctx.env.state.refunded == 0
