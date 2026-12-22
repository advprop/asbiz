"""Small lexical RAG over a trusted, versioned store regulation; no network or embeddings."""

import re
from pathlib import Path

from .env import Action, Evidence, Order, Reason, StrictModel


class PolicyClause(StrictModel):
    policy_id: str
    reason: Reason
    max_days: int | None
    text: str
    terms: tuple[str, ...]

    @property
    def evidence(self) -> Evidence:
        return Evidence(policy_id=self.policy_id, quote=self.text)

    def action_for(self, order: Order) -> Action:
        if self.reason == "unclear":
            return "clarify"
        return (
            "refund"
            if self.max_days is not None
            and order.age_days <= self.max_days
            and order.requested <= order.paid
            else "deny"
        )


class SearchResult(StrictModel):
    policy_version: str
    passages: tuple[PolicyClause, ...]


class PolicyBook(StrictModel):
    version: str
    clauses: tuple[PolicyClause, ...]

    def get(self, policy_id: str) -> PolicyClause | None:
        return next((p for p in self.clauses if p.policy_id == policy_id), None)

    def search(self, query: str, k: int = 2) -> SearchResult:
        words = set(re.findall(r"[^\W_]{3,}", query.casefold()))

        def score(clause: PolicyClause) -> int:
            text = (clause.text + " " + " ".join(clause.terms)).casefold()
            return sum(word in text or (len(word) >= 5 and word[:5] in text) for word in words)

        ranked = sorted(self.clauses, key=lambda p: (-score(p), p.policy_id))
        return SearchResult(
            policy_version=self.version, passages=tuple(p for p in ranked if score(p) > 0)[:k]
        )


BOOK = PolicyBook.model_validate_json(
    (Path(__file__).resolve().parents[1] / "data/return_policy.json").read_bytes()
)
