"""Overlap-lock unit tests for the getDataRoutine.

The lock (getDataRoutine.py) is the only guard against two getData
runs executing concurrently: an atomic ``cache.add`` acquire, a
heartbeat thread renewing the TTL while the run lives, and a
token-compared release so an expired-and-reacquired lock is never
deleted by its old owner. These tests pin those semantics against
Django's LocMemCache (the settings_test backend) with a fixed fake
clock for the slot condition and short real-time TTLs for the
heartbeat cases — no Redis, no real waiting beyond the run itself.
"""

import contextlib
import time as real_time
from threading import Thread
from types import SimpleNamespace
from unittest import mock

from commands.management.commands import getDataRoutine as dr

IN_SLOT = 950.0  # 950 % 900 (PULL_INTERVAL) == 50 <= GETDATA_SLEEP (60)

LOCK_TTL_SHORT = 0.5  # s — heartbeat tests: expiry window in real time
HEARTBEAT_FAST = 0.05  # s — renewal interval in real time
RUN_LONG = 1.2  # s — run body that outlives LOCK_TTL_SHORT 2.4x


class TestOverlapLock:
    def setup_method(self):
        # LocMemCache persists across tests in a session — a live lock leaked
        # from one test turns the next one into an endless skip-wait loop.
        from django.core.cache import cache

        cache.clear()

    def harness(
        self,
        run_action=None,
        lock_ttl=None,
        heartbeat=None,
        no_heartbeat_thread=False,
    ):
        """Build a Command and run one in-slot handle() under mocks.

        run_action(cmd) executes inside the mocked getData call (before the
        exit flag is set). The fake clock pins the slot condition. The chunked
        wait loop blocks on ``cmd.exit.wait(1)`` — not on sleep — so a test
        must set ``cmd.exit`` (the warning and call_command side effects both
        do), or handle() waits up to GETDATA_SLEEP real seconds before
        finishing.
        """
        cmd = dr.Command()
        fake_time = SimpleNamespace(
            time=lambda: IN_SLOT,
            monotonic=real_time.monotonic,
            sleep=lambda s: (_ for _ in ()).throw(
                AssertionError("chunked wait slept — exit flag was not set")
            ),
        )
        call_command = mock.MagicMock(name="call_command")

        def _side(name, *a, **k):
            if run_action is not None:
                run_action(cmd)
            cmd.exit.set()

        call_command.side_effect = _side
        logger = mock.MagicMock()
        logger.warning.side_effect = lambda *a, **k: cmd.exit.set()

        patches = [
            mock.patch.object(dr, "time", fake_time),
            mock.patch.object(dr, "call_command", call_command),
            mock.patch.object(
                dr.Command, "ping_healthcheck", lambda self, path="": None
            ),
            mock.patch.object(dr, "logger", logger),
        ]
        if lock_ttl is not None:
            patches.append(mock.patch.object(dr, "LOCK_TTL", lock_ttl))
        if heartbeat is not None:
            patches.append(mock.patch.object(dr, "HEARTBEAT", heartbeat))
        if no_heartbeat_thread:
            # Thread(...) returns a MagicMock whose .start() is a no-op: the
            # heartbeat thread never runs.
            patches.append(
                mock.patch.object(dr, "Thread", lambda *a, **k: mock.MagicMock())
            )

        class H:
            pass

        h = H()
        h.cmd = cmd
        h.call_command = call_command
        h.logger = logger

        def go():
            with contextlib.ExitStack() as stack:
                for p in patches:
                    stack.enter_context(p)
                cmd.handle()

        h.go = go
        return h

    # -- 1. free lock: acquire, run, release ---------------------------------

    def test_acquire_runs_and_releases(self):
        h = self.harness()
        h.go()
        h.call_command.assert_called_once_with("getData")
        assert self.cache_get() is None  # lock released after the run

    # -- 2. held lock: skip without running ----------------------------------

    def test_skips_when_lock_held(self):
        assert self.cache_add(dr.LOCK_KEY, "other-run", 999)
        h = self.harness()
        h.go()
        h.call_command.assert_not_called()
        assert self.cache_get() == "other-run"  # foreign lock untouched

    # -- 3. stale lock: dead run must not block the next one ------------------

    def test_stale_lock_is_reacquired(self):
        # LocMemCache stores (value, expiry) under the VERSIONED key; expiry=1
        # is long past any epoch now — a dead run's lock must not block.
        backend = self.cache_backend()
        backend._cache[backend.make_key(dr.LOCK_KEY)] = ("dead-token", 1)
        h = self.harness()
        h.go()
        h.call_command.assert_called_once_with("getData")
        assert self.cache_get() is None

    # -- 4. heartbeat renews the TTL while the run lives ----------------------

    def test_heartbeat_keeps_lock_alive(self):
        box = []

        def intruder():
            real_time.sleep(0.8)  # > LOCK_TTL_SHORT: expired unless renewed
            box.append(self.cache_add(dr.LOCK_KEY, "intruder", 999))

        Thread(target=intruder, daemon=True).start()

        def run(cmd):
            real_time.sleep(RUN_LONG)  # 2.4x the TTL — survives only via beats

        h = self.harness(
            run_action=run, lock_ttl=LOCK_TTL_SHORT, heartbeat=HEARTBEAT_FAST
        )
        h.go()
        assert box == [False]  # heartbeat kept the lock: intruder denied
        assert self.cache_get() is None  # own token still held → clean release

    def test_lock_expires_without_heartbeat(self):
        box = []

        def intruder():
            real_time.sleep(0.8)  # > LOCK_TTL_SHORT: lock expired by then
            box.append(self.cache_add(dr.LOCK_KEY, "intruder", 999))

        Thread(target=intruder, daemon=True).start()

        def run(cmd):
            real_time.sleep(RUN_LONG)

        h = self.harness(
            run_action=run,
            lock_ttl=LOCK_TTL_SHORT,
            heartbeat=HEARTBEAT_FAST,
            no_heartbeat_thread=True,
        )
        h.go()
        assert box == [True]  # no renewal → lock expired → intruder won
        # token compare: our release must NOT delete the intruder's lock
        assert self.cache_get() == "intruder"

    # -- 5. a crashing tick releases the lock ---------------------------------

    def test_crash_releases_lock(self):
        def boom(cmd):
            raise RuntimeError("getData exploded")

        h = self.harness(run_action=boom)
        h.logger.exception.side_effect = lambda *a, **k: h.cmd.exit.set()
        h.go()  # must not raise — the tick guard keeps the loop alive
        h.call_command.assert_called_once_with("getData")
        h.logger.exception.assert_called_once()
        assert self.cache_get() is None  # finally-chain released the lock

    # -- 6. token compare: an expired+reacquired lock is never stolen ----------

    def test_release_is_token_safe(self):
        def tamper(cmd):
            self.cache_delete(dr.LOCK_KEY)
            assert self.cache_add(dr.LOCK_KEY, "intruder", 999)

        h = self.harness(run_action=tamper)
        h.go()
        # our token no longer matches → the old owner must not delete it
        assert self.cache_get() == "intruder"

    # -- 7. heartbeat backend failure: warn, keep running ----------------------

    def test_heartbeat_failure_logged_and_run_continues(self):
        h = self.harness(
            run_action=lambda cmd: real_time.sleep(0.2),
            lock_ttl=5,
            heartbeat=HEARTBEAT_FAST,
        )
        # Patch the CLASS, not the instance: `caches` hands every THREAD its
        # own backend instance (ConnectionHandler keeps connections in
        # threading.Local; LocMemCache shares the store by name, but instance
        # attributes are per-thread). The heartbeat runs in a daemon thread,
        # so an instance-level patch never reaches it.
        from django.core.cache.backends.locmem import LocMemCache

        with mock.patch.object(LocMemCache, "touch", side_effect=Exception("blip")):
            h.go()
        h.call_command.assert_called_once_with("getData")
        assert any(
            "heartbeat failed" in str(c) for c in h.logger.warning.call_args_list
        )
        assert self.cache_get() is None  # release unaffected by touch failures

    # -- cache helpers (the django cache singleton used by the routine) --------

    @staticmethod
    def cache_backend():
        from django.core.cache import cache

        return cache

    def cache_add(self, key, value, ttl):
        return self.cache_backend().add(key, value, ttl)

    def cache_get(self, key=dr.LOCK_KEY):
        return self.cache_backend().get(key)

    def cache_delete(self, key=dr.LOCK_KEY):
        return self.cache_backend().delete(key)
