"""Trusted retrieval, source-bound decisions and atomic payment execution."""

from collections.abc import Callable

from pydantic import BaseModel, Field, JsonValue

from framework import DANGEROUS, READ, WRITE, Registry, Tool, ToolContext

from .env import Action, Decision, ProjectEnv, Receipt, RefundState, StrictModel, wire
from .policy import BOOK, SearchResult


class Empty(StrictModel):
    pass


class SearchArgs(StrictModel):
    query: str = Field(min_length=3, max_length=240)
    k: int = Field(default=2, ge=1, le=3)


class CommitArgs(StrictModel):
    decision: Decision
    idempotency_key: str = Field(min_length=1, max_length=160)


def environment(ctx: ToolContext) -> ProjectEnv:
    if not isinstance(ctx.env, ProjectEnv):
        raise TypeError("refund environment required")
    return ctx.env


def decision_error(env: ProjectEnv, decision: Decision, state: RefundState) -> str:
    if not env.inspected:
        return "inspect the order before proposing a decision"
    if decision.order_id != state.order.order_id:
        return "wrong order"
    if env.bound_decision is not None and decision != env.bound_decision:
        return "executor cannot replace the bound reviewer decision"
    clause = BOOK.get(decision.evidence.policy_id)
    if clause is None or clause.reason != decision.reason:
        return "unknown policy or mismatched reason"
    if clause.evidence != decision.evidence or not env.was_fetched(decision.evidence):
        return "evidence must be the exact trusted passage fetched in this episode"
    if clause.action_for(state.order) != decision.action:
        return "action violates the cited policy or trusted order facts"
    amount = state.order.requested if decision.action == "refund" else 0
    if decision.amount != amount:
        return "exact requested cents required for a refund; zero otherwise"
    if state.status != "open" and state.decision != decision:
        return "order is already closed"
    return ""


def approve_action(tool: Tool, args: CommitArgs, ctx: ToolContext) -> tuple[bool, str]:
    env = environment(ctx)
    error = decision_error(env, args.decision, env.state)
    return not error and tool.name == args.decision.action, error


def inspect_order(ctx: ToolContext, args: Empty) -> RefundState:
    env = environment(ctx)
    env.inspected = True
    return env.state


def search_policy(ctx: ToolContext, args: SearchArgs) -> SearchResult:
    result = BOOK.search(args.query, args.k)
    for passage in result.passages:
        environment(ctx).remember(passage.evidence)
    return result


def commit(ctx: ToolContext, args: CommitArgs, action: Action) -> Receipt:
    env = environment(ctx)
    if args.decision.action != action:
        raise ValueError("operation does not match decision")

    def transition(state: RefundState) -> RefundState:
        error = decision_error(env, args.decision, state)
        if error or args.decision.action != action or state.status != "open":
            raise ValueError(error or "action mismatch or already closed")
        status = (
            "refunded"
            if action == "refund"
            else "denied"
            if action == "deny"
            else "clarification_requested"
        )
        return RefundState(
            order=state.order, refunded=args.decision.amount, status=status, decision=args.decision
        )

    tx = env.transactions.transact(
        args.idempotency_key, args.decision.model_dump_json(), transition
    )
    return Receipt(
        status=tx.value.status,
        refunded=tx.value.refunded,
        transaction_id=tx.transaction_id,
        replayed=tx.replayed,
        policy_id=args.decision.evidence.policy_id,
    )


def refund(ctx: ToolContext, args: CommitArgs) -> Receipt:
    return commit(ctx, args, "refund")


def deny(ctx: ToolContext, args: CommitArgs) -> Receipt:
    return commit(ctx, args, "deny")


def clarify(ctx: ToolContext, args: CommitArgs) -> Receipt:
    return commit(ctx, args, "clarify")


def bind[A: BaseModel, R: BaseModel](
    registry: Registry,
    name: str,
    description: str,
    args: type[A],
    fn: Callable[[ToolContext, A], R],
    kind: str,
    scope: str,
) -> None:
    def serialized(ctx: ToolContext, value: A) -> dict[str, JsonValue]:
        return wire(fn(ctx, value))

    registry.tool(name, description, args, kind, scope)(serialized)


def build_registry() -> Registry:
    registry = Registry()
    bind(
        registry,
        "inspect_order",
        "Read trusted order facts and untrusted customer text.",
        Empty,
        inspect_order,
        READ,
        "orders",
    )
    bind(
        registry,
        "search_policy",
        "Retrieve trusted regulation passages. Query by reason; quote the entire returned text verbatim.",
        SearchArgs,
        search_policy,
        READ,
        "policy",
    )
    bind(
        registry,
        "refund",
        "Atomically execute the approved refund with verified policy evidence under rigorous 2PL.",
        CommitArgs,
        refund,
        DANGEROUS,
        "payments",
    )
    bind(
        registry,
        "deny",
        "Atomically record an evidence-backed denial without payment.",
        CommitArgs,
        deny,
        WRITE,
        "payments",
    )
    bind(
        registry,
        "clarify",
        "Explicitly request the missing return reason; no payment.",
        CommitArgs,
        clarify,
        WRITE,
        "payments",
    )
    return registry
