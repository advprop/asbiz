"""HTTP mocks exercise real API parsing and accounting without network access."""

import json
from decimal import Decimal

import httpx

from my_project.decision_bench import DEFAULTS, observe, summarize
from my_project.env import RefundState
from my_project.scenarios import SCENARIOS


def respond(candidate, body, status=200):
    def handle(request):
        data = json.loads(request.content)
        assert data["model"] == candidate.model
        assert request.url.path == "/api/v1/" + candidate.endpoint
        return httpx.Response(status, json=body)

    with httpx.Client(
        base_url="https://openrouter.ai/api/v1/", transport=httpx.MockTransport(handle)
    ) as client:
        return observe(
            client, candidate, RefundState.model_validate(SCENARIOS[0].initial_state), "control", 1
        )


def test_decision_response_accepts_optional_probabilities_and_records_cost():
    row = respond(
        DEFAULTS[0],
        {
            "id": "r",
            "model": "pinned",
            "answers": {"decision": {"type": "choice", "choice": "refund"}},
            "usage": {"input_tokens": 20, "output_tokens": 0, "cost": 0.00001},
        },
    )
    assert row.correct
    assert row.response_model == "pinned"
    assert row.usage.cost == Decimal("0.00001")


def test_invalid_billed_prediction_is_not_free_or_successful():
    row = respond(
        DEFAULTS[2],
        {
            "id": "r",
            "model": "pinned",
            "choices": [{"message": {"content": "not JSON"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 2, "cost": 0.00002},
        },
    )
    assert not row.correct
    assert row.error
    summary = summarize([row], DEFAULTS[2])
    assert summary.reported_cost_usd == Decimal("0.00002")
    assert summary.median_valid_latency_s is None


def test_http_failure_preserves_unknown_cost_and_rejects_error_body():
    row = respond(DEFAULTS[0], {"error": "private response"}, status=429)
    assert row.error == "HTTP 429"
    assert "private" not in row.model_dump_json()
    summary = summarize([row], DEFAULTS[0])
    assert summary.reported_cost_usd is None
    assert summary.successes == 0


def test_chat_and_decisions_share_the_same_eligibility_question():
    row = respond(
        DEFAULTS[2],
        {
            "id": "r",
            "model": "pinned",
            "choices": [{"message": {"content": '{"action":"refund"}'}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 20, "completion_tokens": 2},
        },
    )
    assert row.correct
    assert summarize([row], DEFAULTS[2]).reported_cost_usd is None
