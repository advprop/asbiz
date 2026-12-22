"""Concurrent simulator transactions without models, network calls or sleeps."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest
from pydantic import BaseModel

from my_project.transactions import AtomicStore, TransactionResult


class Payment(BaseModel, frozen=True):
    paid: int = 0


def pay_once(state: Payment) -> Payment:
    if state.paid:
        raise ValueError("order already closed")
    return Payment(paid=10_000)


def test_concurrent_retries_commit_once() -> None:
    store = AtomicStore(Payment())
    start = Barrier(24, timeout=5)

    def pay() -> TransactionResult[Payment]:
        start.wait()
        return store.transact("return-1", "refund 10000", pay_once)

    with ThreadPoolExecutor(max_workers=24) as pool:
        calls = [pool.submit(pay) for _ in range(24)]
        results = [call.result(timeout=6) for call in calls]
    assert store.commits == 1
    assert sum(r.replayed for r in results) == 23
    assert len({r.transaction_id for r in results}) == 1
    assert all(r.value == Payment(paid=10_000) for r in results)


def test_replay_preserves_original_result_and_rejects_conflicts() -> None:
    store = AtomicStore(Payment())
    original = store.transact("first", "reserve", lambda state: state)
    store.transact("second", "refund", pay_once)
    replay = store.transact("first", "reserve", pay_once)
    assert replay.replayed and replay.transaction_id == original.transaction_id
    assert replay.value == original.value == Payment()
    with pytest.raises(ValueError, match="different command"):
        store.transact("second", "refund 999999", pay_once)
    assert store.read() == Payment(paid=10_000) and store.commits == 2


def test_competing_keys_recheck_order_inside_transaction() -> None:
    store = AtomicStore(Payment())
    start = Barrier(2, timeout=5)

    def pay(key: str) -> bool:
        start.wait()
        try:
            store.transact(key, "refund", pay_once)
        except ValueError as exc:
            assert str(exc) == "order already closed"
            return False
        return True

    with ThreadPoolExecutor(max_workers=2) as pool:
        calls = [pool.submit(pay, key) for key in ("first", "second")]
        assert sum(call.result(timeout=6) for call in calls) == 1
    assert store.read() == Payment(paid=10_000) and store.commits == 1


def test_reader_waits_for_rollback_after_partial_write() -> None:
    store = AtomicStore(Payment())
    written, reading, release = Event(), Event(), Event()

    def fail() -> None:
        written.set()
        assert release.wait(timeout=5)
        raise RuntimeError("interrupted before journal update")

    def read() -> Payment:
        reading.set()
        return store.read()

    with ThreadPoolExecutor(max_workers=2) as pool:
        writer = pool.submit(store.transact, "key", "refund", pay_once, after_write=fail)
        try:
            assert written.wait(timeout=5)
            reader = pool.submit(read)
            assert reading.wait(timeout=5)
            with pytest.raises(TimeoutError):
                reader.result(timeout=0.1)
        finally:
            release.set()
        with pytest.raises(RuntimeError, match="interrupted"):
            writer.result(timeout=5)
        assert reader.result(timeout=5) == Payment()
    assert store.commits == 0
    assert not store.transact("key", "refund", pay_once).replayed
    assert store.read() == Payment(paid=10_000) and store.commits == 1


def test_store_requires_frozen_model() -> None:
    class Mutable(BaseModel):
        paid: int = 0

    with pytest.raises(TypeError, match="frozen"):
        AtomicStore(Mutable())
