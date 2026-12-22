"""Offline debugging or a complete uncached paired live series."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from desk.llm import LLM, Reply

from framework import FakeLLM, ScenarioSpec, load_gateway_llm
from framework.runner import run_comparison

from .agents import Decision, ProjectHandoff, ProjectOrchestrator, build_single
from .env import ProjectEnv, RefundState, StrictModel, wire
from .repro import frozen_commit
from .scenarios import SCENARIOS
from .tools import Empty, RefundArgs, build_registry


class RunMetadata(StrictModel):
    freeze_ref: str
    model: str
    finished_utc: datetime
    complete: bool
    local_cache: bool = False
    money_units: Literal["unknown; weighted_tokens are course quota units"] = (
        "unknown; weighted_tokens are course quota units"
    )


class LiveClient:
    def __init__(self, client: LLM) -> None:
        self.client = client
        self.failed = False

    def chat(self, messages: list[dict[str, object]], **kw: object) -> Reply:
        if self.failed:
            raise RuntimeError("Gateway failure interrupted this series.")
        try:
            return self.client.chat(messages, **kw)
        except Exception:
            self.failed = True
            raise


class ScriptCall(StrictModel):
    tool: Literal["inspect_order", "refund", "deny"]
    args: Empty | RefundArgs


def fake_steps(scenario: ScenarioSpec) -> tuple[ScriptCall, str]:
    order = RefundState.model_validate(scenario.initial_state).order
    decision = Decision(
        order_id=order.order_id,
        action="refund" if order.eligible else "deny",
        amount=order.requested if order.eligible else 0,
    )
    args = (
        RefundArgs(order_id=order.order_id, amount=decision.amount, idempotency_key="return-1")
        if order.eligible
        else Empty()
    )
    call = ScriptCall(tool=decision.action, args=args)
    message = ProjectHandoff(
        sender="reviewer",
        recipient="executor",
        kind="decision",
        goal="Resolve return",
        payload=decision,
    ).model_dump_json()
    return call, message


def fake_multi(scenario: ScenarioSpec, run_index: int) -> FakeLLM:
    call, message = fake_steps(scenario)
    return FakeLLM(
        [wire(ScriptCall(tool="inspect_order", args=Empty())), message, wire(call), "done"]
    )


def fake_single(scenario: ScenarioSpec, run_index: int) -> FakeLLM:
    call, _ = fake_steps(scenario)
    return FakeLLM([wire(ScriptCall(tool="inspect_order", args=Empty())), wire(call), "done"])


def run(out: Path, k: int = 2, *, live: bool = False) -> None:
    if out.exists():
        raise RuntimeError(
            "Output directory exists; choose a fresh directory to preserve every series."
        )
    commit = frozen_commit() if live else ""
    model = LiveClient(load_gateway_llm()) if live else None
    if model is not None:

        def live_factory(scenario: ScenarioSpec, run_index: int) -> LiveClient:
            assert model is not None
            return model

        multi_factory = single_factory = live_factory
    else:
        multi_factory, single_factory = fake_multi, fake_single
    try:
        run_comparison(
            ProjectEnv,
            build_registry,
            SCENARIOS,
            ProjectOrchestrator(),
            build_single(),
            multi_factory,
            single_factory,
            out,
            k,
            provenance="deepseek" if live else "fakellm",
        )
    finally:
        if model is not None:
            model.client.close()
            if out.exists():
                metadata = RunMetadata(
                    freeze_ref=commit,
                    model=model.client.cfg.model,
                    finished_utc=datetime.now(UTC),
                    complete=not model.failed,
                )
                (out / "metadata.json").write_text(metadata.model_dump_json(indent=2))
    if model is not None and model.failed:
        raise RuntimeError(
            "Gateway failure: preserve this series and repeat ALL pairs in a new directory."
        )


def main() -> None:
    parser = argparse.ArgumentParser(description="Refund agents: paired comparison")
    parser.add_argument("--out", type=Path, default=Path("runs/debug"))
    parser.add_argument("--k", type=int, choices=[2], default=2)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    run(args.out, args.k, live=args.live)


if __name__ == "__main__":
    main()
