import logging
import os
import signal
import time
from threading import Event, Thread

import requests
from django.conf import settings
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import BaseCommand

logger = logging.getLogger("getData")

# Per-run overlap lock: short TTL renewed by a heartbeat thread while the run is
# live, so a hard-killed run's lock self-expires within ~2 min instead of stalling a
# restarted routine for its full life. Configurable here.
LOCK_KEY = "getData_routine_lock"
LOCK_TTL = 120  # s — short on purpose (dead lock self-expires; live run renews it)
HEARTBEAT = 30  # s — renewal interval while the run is live (TTL >> HEARTBEAT)


class Command(BaseCommand):
    help = (
        "Run all installed analyses on the PULL_INTERVAL schedule. "
        "The getdata container starts this command; manual use is for debugging only."
    )

    def __init__(self, *args, **kwargs):
        self.exit = Event()
        signal.signal(signal.SIGINT, self.__handler)
        signal.signal(
            signal.SIGTERM, self.__handler
        )  # SIGTERM (docker stop) = graceful stop
        super().__init__(*args, **kwargs)

    def __handler(self, sig, frame):
        # log the REAL signal name — SIGINT and SIGTERM both arrive here
        # (the routine registers handlers for both)
        logger.info("received %s, stops fetching new Data.", signal.Signals(sig).name)
        self.exit.set()

    def _heartbeat(self, stop: Event) -> None:
        """Renew the overlap lock while this run is alive (daemon thread)."""
        while not stop.wait(HEARTBEAT):
            try:
                cache.touch(LOCK_KEY, LOCK_TTL)
            except Exception:
                logger.warning("getDataRoutine: lock heartbeat failed; run continues")

    def handle(self, *args, **options):
        sleep_sec = getattr(
            settings, "GETDATA_SLEEP", 60
        )  # time between checks if it's time to fetch data in seconds.
        while not self.exit.is_set():
            if time.time() % settings.PULL_INTERVAL.seconds <= sleep_sec:
                # overlap lock: atomic cache.add holds the lock; heartbeat thread
                # renews it while the run is live; released in the finally below
                stop_heartbeat = Event()
                LOCK_TOKEN = f"{os.getpid()}-{time.time():.0f}"
                lock_acquired = cache.add(LOCK_KEY, LOCK_TOKEN, LOCK_TTL)
                if not lock_acquired:
                    logger.warning(
                        "getDataRoutine: another run holds the lock - skipping this tick"
                    )
                else:
                    Thread(
                        target=self._heartbeat, args=(stop_heartbeat,), daemon=True
                    ).start()
                    try:
                        try:
                            # send healthcheck signal start
                            self.ping_healthcheck("/start")
                            # execute getData
                            call_command("getData")
                            # send healthcheck signal
                            self.ping_healthcheck()
                        except Exception:
                            # a crashing tick must not kill the routine — log,
                            # keep the loop alive, retry on the next wake. Module
                            # errors are caught per-instance inside getData; this
                            # catches what escapes (warmup, executor setup,
                            # transient backend loss).
                            logger.exception(
                                "getDataRoutine: tick failed - continuing loop"
                            )
                    finally:
                        stop_heartbeat.set()
                        try:
                            # release only if we still own the lock (token compare): in the
                            # narrow window where the heartbeat thread died AND the TTL
                            # expired AND another run acquired the lock, an unconditional
                            # delete would remove THEIR lock
                            if cache.get(LOCK_KEY) == LOCK_TOKEN:
                                cache.delete(LOCK_KEY)
                        except Exception:
                            logger.warning(
                                "getDataRoutine: lock release failed (expires in <=%ss)",
                                LOCK_TTL,
                            )
            # One-second chunks ensure prompt stops on musl, where Event.set()
            # in a signal handler may not wake an in-progress Event.wait().
            deadline = time.monotonic() + sleep_sec
            while not self.exit.is_set() and time.monotonic() < deadline:
                self.exit.wait(1)
        self.exit.clear()

    def ping_healthcheck(self, url_appendix=""):
        if not settings.DEBUG and getattr(settings, "HEALTHCHECK_PING_URL", ""):
            try:
                requests.get(settings.HEALTHCHECK_PING_URL + url_appendix, timeout=10)
            except requests.RequestException as e:
                logger.error("Healthcheck Ping failed: %s" % e)
