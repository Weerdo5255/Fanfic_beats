"""A FIFO semaphore whose size is read from the current settings each time it is checked (server.md 8)."""
from __future__ import annotations

import threading
from collections.abc import Callable
from typing import TYPE_CHECKING

from ..errors import LlmError

if TYPE_CHECKING:
    from . import CancelToken


def cancelled() -> LlmError:
    """The error of a request that was cancelled."""
    return LlmError('cancelled', 'The request was cancelled.')


class _Waiter:
    __slots__ = ('admitted', 'released')

    def __init__(self) -> None:
        self.admitted = False
        self.released = False


class FifoSemaphore:
    """Requests run in arrival order, at most `limit()` at once.

    A waiter reports how many running requests must finish before it starts (`ahead`), on its own thread and only
    when the number changes. The semaphore lock is a leaf: `limit()` is read before taking it, and no callback runs
    while it is held.
    """

    def __init__(self, limit: Callable[[], int]) -> None:
        self._limit = limit
        self._cond = threading.Condition(threading.Lock())
        self._active = 0
        self._queue: list[_Waiter] = []
        self._version = 0   # bumped on every change that can move a waiter

    def acquire(self, cancel: CancelToken, on_queued: Callable[[int], None]) -> Callable[[], None]:
        """Waits for a slot and returns an idempotent release(). Raises LlmError('cancelled') when `cancel` is set
        before the slot is granted."""
        if cancel.is_set():
            raise cancelled()
        w = _Waiter()
        unregister = cancel.on_cancel(self._changed)
        reported = -1
        try:
            lim = self._limit()
            with self._cond:
                self._queue.append(w)
                if self._admit(lim):   # may admit an earlier waiter too (the limit was raised): wake it
                    self._changed_locked()
            while not w.admitted:
                lim = self._limit()
                with self._cond:
                    if cancel.is_set() and not w.admitted:
                        raise cancelled()
                    if self._admit(lim):
                        self._changed_locked()
                    if w.admitted:
                        break
                    ahead = max(0, self._active - lim) + self._queue.index(w) + 1
                    seen = self._version
                if ahead != reported:
                    reported = ahead
                    on_queued(ahead)
                with self._cond:
                    if not w.admitted and not cancel.is_set() and seen == self._version:
                        self._cond.wait()
        except BaseException:
            unregister()
            self._drop(w)
            raise
        unregister()
        return lambda: self._release(w)

    def pump(self) -> None:
        """Admits waiters after the limit was raised and lets the others recompute their place."""
        lim = self._limit()
        with self._cond:
            self._admit(lim)
            self._changed_locked()

    def _admit(self, lim: int) -> bool:
        admitted = False
        while self._queue and self._active < lim:
            self._queue.pop(0).admitted = True
            self._active += 1
            admitted = True
        return admitted

    def _changed_locked(self) -> None:
        self._version += 1
        self._cond.notify_all()

    def _changed(self) -> None:
        with self._cond:
            self._changed_locked()

    def _release(self, w: _Waiter) -> None:
        lim = self._limit()
        with self._cond:
            if w.released:
                return
            w.released = True
            self._active -= 1
            self._admit(lim)
            self._changed_locked()

    def _drop(self, w: _Waiter) -> None:
        """Undoes an acquire that ended with an exception: leaves the queue, or gives back a slot already granted."""
        lim = self._limit()
        with self._cond:
            if w.admitted:
                if not w.released:
                    w.released = True
                    self._active -= 1
            elif w in self._queue:
                self._queue.remove(w)
            self._admit(lim)
            self._changed_locked()
