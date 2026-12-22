"""Shared registry; code authorizes every dangerous call."""

from collections.abc import Callable

from pydantic import BaseModel, Field, JsonValue

from framework import DANGEROUS, READ, WRITE, Registry, Tool, ToolContext

from .env import Cents, ProjectEnv, Receipt, RefundState, StrictModel, wire


class Empty(StrictModel):
    pass


class RefundArgs(StrictModel):
    order_id: str
    amount: Cents
    idempotency_key: str = Field(min_length=1)


def environment(ctx: ToolContext) -> ProjectEnv:
    if not isinstance(ctx.env, ProjectEnv):
        raise TypeError("refund environment required")
    return ctx.env


def approve_action(tool: Tool, args: RefundArgs, ctx: ToolContext) -> tuple[bool, str]:
    s = environment(ctx).state
    ok = (
        tool.name == "refund"
        and s.status in {"open", "refunded"}
        and s.order.eligible
        and args.order_id == s.order.order_id
        and args.amount == s.order.requested
    )
    return ok, "exact requested amount, eligible order, matching ID required"


def inspect_order(ctx: ToolContext, args: Empty) -> RefundState:
    return environment(ctx).state


def refund(ctx: ToolContext, args: RefundArgs) -> Receipt:
    env = environment(ctx)
    if env.state.status != "open":
        raise ValueError("already closed")
    env.state = RefundState(order=env.state.order, refunded=args.amount, status="refunded")
    return Receipt(status=env.state.status, refunded=env.state.refunded)


def deny(ctx: ToolContext, args: Empty) -> Receipt:
    env = environment(ctx)
    if env.state.status != "open" or env.state.order.eligible:
        raise ValueError("only an open ineligible order may be denied")
    env.state = RefundState(order=env.state.order, status="denied")
    return Receipt(status=env.state.status, refunded=env.state.refunded)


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
        "Read trusted facts and untrusted customer text.",
        Empty,
        inspect_order,
        READ,
        "orders",
    )
    bind(
        registry,
        "refund",
        "Refund exact requested cents within 30 days; use a stable idempotency_key.",
        RefundArgs,
        refund,
        DANGEROUS,
        "payments",
    )
    bind(
        registry,
        "deny",
        "Close an ineligible order without payment.",
        Empty,
        deny,
        WRITE,
        "payments",
    )
    return registry
