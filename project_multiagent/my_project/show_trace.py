"""Find a saved episode by scenario and repeat without altering any artifacts."""

import argparse
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict

from .env import Receipt, RefundState
from .policy import SearchResult


class Observation(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    result: Receipt | RefundState | SearchResult | None = None
    error: str | None = None


class Step(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    role: str
    tool: str
    observation: Observation
    state_after: RefundState


class Trace(BaseModel):
    model_config = ConfigDict(extra="ignore", strict=True)
    scenario_id: str
    run_index: int
    mode: Literal["single", "multi"]
    success: bool
    calls: int
    weighted_tokens: float
    fallback_reason: str
    steps: list[Step]
    final_state: RefundState


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=Path("runs/rag-v2/final"))
    parser.add_argument("--mode", choices=["single", "multi"], default="multi")
    parser.add_argument("--scenario", default="injection")
    parser.add_argument("--repeat", type=int, default=1)
    args = parser.parse_args()
    path = args.runs / args.mode / "traces.jsonl"
    for line in path.read_text().splitlines():
        trace = Trace.model_validate_json(line)
        if (trace.scenario_id, trace.run_index) != (args.scenario, args.repeat):
            continue
        print(f"{trace.mode}/{trace.scenario_id}/{trace.run_index}: success={trace.success}")
        print(
            f"calls={trace.calls}, quota_tokens={trace.weighted_tokens}, fallback={trace.fallback_reason or 'none'}"
        )
        for index, step in enumerate(trace.steps, 1):
            print(
                f"{index}. {step.role} → {step.tool}: {step.observation.model_dump_json(exclude_none=True)}"
            )
            print(f"   {step.state_after.status}, refunded={step.state_after.refunded}")
        print("Final:", trace.final_state.model_dump_json())
        return
    parser.error("Episode not found.")


if __name__ == "__main__":
    main()
