"""In-process rigorous two-phase locking for one simulator and its replay journal."""

from collections.abc import Callable
from dataclasses import dataclass
from threading import RLock

from pydantic import BaseModel


@dataclass(frozen=True)
class TransactionResult[S: BaseModel]:
    value: S
    replayed: bool
    transaction_id: str


@dataclass(frozen=True)
class _Commit[S: BaseModel]:
    command: str
    value: S
    transaction_id: str


class AtomicStore[S: BaseModel]:
    """Always lock state then journal before writing. Both stay locked through rollback."""

    def __init__(self, initial: S) -> None:
        if not type(initial).model_config.get("frozen"):
            raise TypeError("state must be a frozen Pydantic model")
        self._state = initial.model_copy(deep=True)
        self._journal: dict[str, _Commit[S]] = {}
        self._state_lock = RLock()
        self._journal_lock = RLock()
        self._writing = False

    def read(self) -> S:
        with self._state_lock:
            return self._state.model_copy(deep=True)

    @property
    def commits(self) -> int:
        with self._journal_lock:
            return len(self._journal)

    def transact(
        self,
        key: str,
        command: str,
        transition: Callable[[S], S],
        *,
        after_write: Callable[[], None] | None = None,
    ) -> TransactionResult[S]:
        if not key.strip():
            raise ValueError("empty idempotency key")
        with self._state_lock, self._journal_lock:
            if self._writing:
                raise RuntimeError("nested transaction")
            if prior := self._journal.get(key):
                if prior.command != command:
                    raise ValueError("key already used for a different command")
                return TransactionResult(
                    prior.value.model_copy(deep=True), True, prior.transaction_id
                )

            before = self._state
            self._writing = True
            try:
                value = transition(before.model_copy(deep=True))
                if type(value) is not type(before):
                    raise TypeError("transition changed state type")
                self._state = value.model_copy(deep=True)
                if after_write is not None:
                    after_write()
                tx_id = f"tx-{len(self._journal) + 1}"
                self._journal[key] = _Commit(command, self._state, tx_id)
                return TransactionResult(self._state.model_copy(deep=True), False, tx_id)
            except BaseException:
                self._state = before
                self._journal.pop(key, None)
                raise
            finally:
                self._writing = False
