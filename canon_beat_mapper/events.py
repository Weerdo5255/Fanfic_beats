"""The event stream's server side (design 2.11, 6): one scheduler thread for timed work, and the hub that sends
events to every open stream, coalesces frequent ones and forgets clients that went away.

Lock rules (design 3.7): the hub lock and the scheduler lock are leaves. `publish` and `coalesce` only queue work
under the hub lock and return; coalesced `make()` functions and `on_expire` callbacks run on the scheduler thread
with no lock held.
"""
from __future__ import annotations

import heapq
import itertools
import logging
import queue
import threading
import time
from collections.abc import Callable
from typing import Any

from .jscompat import js_json

log = logging.getLogger(__name__)

QUEUE_LINES = 1000          # lines a slow stream may have waiting before it is closed
CLIENT_TTL_S = 600          # a client is forgotten 10 minutes after its stream closed (or its last request)


class Scheduler:
    """One daemon thread that runs functions at given times (time.monotonic() based). A function always runs on
    the scheduler thread with no lock held; an exception is logged and the loop goes on."""

    def __init__(self, lock: Any = None) -> None:
        self._cond = threading.Condition(lock if lock is not None else threading.Lock())
        self._heap: list[tuple[float, int, Callable[[], None]]] = []
        self._seq = itertools.count()
        self._stopped = False
        self.thread: threading.Thread | None = None

    def start(self) -> None:
        """Starts the thread; functions scheduled before run once it is up."""
        if self.thread is None:
            self.thread = threading.Thread(target=self._loop, name='scheduler', daemon=True)
            self.thread.start()

    def call_at(self, due_s: float, fn: Callable[[], None]) -> None:
        with self._cond:
            heapq.heappush(self._heap, (due_s, next(self._seq), fn))
            self._cond.notify()

    def call_soon(self, fn: Callable[[], None]) -> None:
        self.call_at(time.monotonic(), fn)

    def call_later(self, delay_s: float, fn: Callable[[], None]) -> None:
        self.call_at(time.monotonic() + delay_s, fn)

    def every(self, period_s: float, fn: Callable[[], None]) -> None:
        """Runs fn every period_s seconds, the first time after one period; the next run is armed after fn returns."""
        def run() -> None:
            try:
                fn()
            finally:
                self.call_later(period_s, run)
        self.call_later(period_s, run)

    def stop(self) -> None:
        """Ends the thread after the function it is running, if any. Pending functions are dropped."""
        with self._cond:
            self._stopped = True
            self._cond.notify()

    def _loop(self) -> None:
        while True:
            with self._cond:
                while True:
                    if self._stopped:
                        return
                    now = time.monotonic()
                    if self._heap and self._heap[0][0] <= now:
                        fn = heapq.heappop(self._heap)[2]
                        break
                    self._cond.wait(self._heap[0][0] - now if self._heap else None)
            try:
                fn()
            except Exception:
                log.exception('A scheduled task failed')


class Conn:
    """One open /api/events stream. Lines are JSON text; `prelude` buffers them while the stream's first
    snapshots are being built (design 6.1)."""

    def __init__(self, client: str) -> None:
        self.client = client
        self.q: queue.Queue[str | None] = queue.Queue(QUEUE_LINES)    # None only wakes the reader (kill)
        self.dead = False
        self.prelude: list[str] | None = []

    def next_line(self, timeout_s: float) -> str | None:
        """The next line to write, waiting up to timeout_s; None when there is none yet."""
        try:
            return self.q.get(timeout=timeout_s)
        except queue.Empty:
            return None

    def kill(self) -> None:
        """Marks the stream dead and wakes its thread (waiting in next_line), which ends it."""
        self.dead = True
        try:
            self.q.put_nowait(None)
        except queue.Full:
            pass

    def _put(self, line: str) -> None:
        """Queues a line (caller holds the hub lock). A full queue only marks the stream dead: its own thread
        ends it and calls disconnect()."""
        if self.prelude is not None:
            if len(self.prelude) < QUEUE_LINES:
                self.prelude.append(line)
                return
        else:
            try:
                self.q.put_nowait(line)
                return
            except queue.Full:
                pass
        self.dead = True


class _Client:
    __slots__ = ('closed_at', 'conn', 'last_seen')

    def __init__(self, now: float) -> None:
        self.conn: Conn | None = None
        self.closed_at: float | None = None
        self.last_seen = now


class EventHub:
    """Open event streams, the client registry and coalesced events."""

    def __init__(self, sched: Scheduler, lock: Any = None) -> None:
        self.sched = sched
        self._lock = lock if lock is not None else threading.Lock()
        self._clients: dict[str, _Client] = {}
        self._pending: set[str] = set()
        self.on_expire: list[Callable[[str], None]] = []

    def connect(self, client: str) -> Conn:
        """Registers a new stream of a client (its lines are buffered until begin()); an older stream of the same
        client is marked dead."""
        conn = Conn(client)
        with self._lock:
            c = self._clients.get(client)
            if c is None:
                c = self._clients[client] = _Client(time.monotonic())
            if c.conn is not None:
                c.conn.kill()
            c.conn, c.closed_at = conn, None
        return conn

    def begin(self, conn: Conn, first: list[tuple[str, dict]]) -> None:
        """Puts the stream's first events on its queue, then the lines published since connect(), and stops
        buffering (design 6.1)."""
        lines = [_line(t, payload) for t, payload in first]
        with self._lock:
            buffered, conn.prelude = conn.prelude or [], None
            for line in lines + buffered:
                conn._put(line)

    def disconnect(self, conn: Conn) -> None:
        """Called by the stream's own thread when the stream ended; the client's expiry clock starts."""
        with self._lock:
            conn.dead = True
            c = self._clients.get(conn.client)
            if c is not None and c.conn is conn:
                c.conn, c.closed_at = None, time.monotonic()

    def publish(self, type_: str, payload: dict, to: str | None = None) -> None:
        """Sends an event to every stream (or to the streams of client `to`). Never blocks."""
        line = _line(type_, payload)
        with self._lock:
            for client, c in self._clients.items():
                if c.conn is not None and (to is None or client == to):
                    c.conn._put(line)

    def coalesce(self, key: str, delay_s: float, make: Callable[[], tuple[str, dict] | None]) -> None:
        """Publishes make()'s event after delay_s, once for all calls with this key in the meantime; make() runs
        on the scheduler thread and builds the event from the state at that time (None: nothing to send)."""
        with self._lock:
            if key in self._pending:
                return
            self._pending.add(key)
        self.sched.call_later(delay_s, lambda: self._fire(key, make))

    def _fire(self, key: str, make: Callable[[], tuple[str, dict] | None]) -> None:
        with self._lock:
            self._pending.discard(key)
        event = make()
        if event is not None:
            self.publish(*event)

    def touch(self, client: str) -> None:
        """A request of this client: it is still around."""
        now = time.monotonic()
        with self._lock:
            c = self._clients.get(client)
            if c is None:
                self._clients[client] = _Client(now)
            else:
                c.last_seen = now

    def has_streams(self) -> bool:
        with self._lock:
            return any(c.conn is not None for c in self._clients.values())

    def streams(self) -> list[Conn]:
        """The open streams."""
        with self._lock:
            return [c.conn for c in self._clients.values() if c.conn is not None]

    def expire(self) -> None:
        """Forgets clients with no stream whose stream closed, or whose last request came, 10 minutes ago, then
        tells on_expire about each (run by the scheduler every minute)."""
        now = time.monotonic()
        with self._lock:
            gone = [k for k, c in self._clients.items()
                    if c.conn is None and now - max(c.closed_at or 0, c.last_seen) >= CLIENT_TTL_S]
            for k in gone:
                del self._clients[k]
        for client in gone:
            for fn in self.on_expire:
                try:
                    fn(client)
                except Exception:
                    log.exception('Could not forget client %s', client)

    def close_all(self) -> None:
        """Ends every stream (shutdown)."""
        with self._lock:
            for c in self._clients.values():
                if c.conn is not None:
                    c.conn.kill()


def _line(type_: str, payload: dict) -> str:
    return js_json({'type': type_, **payload})
