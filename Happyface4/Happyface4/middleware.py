"""
Custom middleware for HappyFace4.

ConditionalCacheMiddleware: Keeps getData writes out of the page cache. While
getData is running it marks the request and the response carries a
``Cache-Control: max-age=0, ...`` header, so Django's UpdateCacheMiddleware
does not store it — users may still be served the stale but complete
previously cached page.

TimezoneMiddleware: Activates the browser's timezone per request
and keys the page cache by it.
"""

import logging
import zoneinfo
from urllib.parse import unquote

from django.core.cache import cache
from django.utils import timezone
from django.utils.deprecation import MiddlewareMixin

logger = logging.getLogger("Happyface4")

TIMEZONE_COOKIE_NAME = "hf_timezone"


class ConditionalCacheMiddleware(MiddlewareMixin):
    """
    Prevents the page cache from storing incomplete data during getData.

    When getData is running, database updates may be in progress (deleting old
    records and inserting new ones). This middleware keeps responses produced
    during that window out of the page cache:

    1. Checks for the 'getData_in_progress' flag in Redis before each request
    2. If the flag is set, the request is marked so the response will not be
       stored
    3. The response then carries ``Cache-Control: max-age=0, ...``, which
       stops Django's UpdateCacheMiddleware from storing it in the page cache
    4. Users with a cached page continue to see the stale but complete copy;
       after getData completes, the cache is invalidated and rebuilt

    A request that misses the cache can still render the in-progress database
    state, but that response is not stored.
    """

    def process_request(self, request):
        """
        Check if getData is currently running.
        If so, mark the request so process_response prevents caching.
        """
        try:
            if cache.get("getData_in_progress"):
                # The flag itself does not disable caching — it only marks the
                # request; process_response turns it into a no-store header.
                request._cache_update_disabled = True
                logger.debug(
                    f"getData in progress - cache updates disabled for {request.path}"
                )
        except Exception as e:
            # Don't break requests if cache check fails
            logger.warning(f"Failed to check getData_in_progress flag: {e}")

        return None

    def process_response(self, request, response):
        """
        If getData is running, add headers to prevent this response from being
        stored in the page cache by Django's UpdateCacheMiddleware.
        """
        if getattr(request, "_cache_update_disabled", False):
            # max-age=0 tells Django's UpdateCacheMiddleware not to store this
            # response in the page cache; users may still be served the stale
            # but complete previously cached page.
            response["Cache-Control"] = (
                "max-age=0, private, no-cache, no-store, must-revalidate"
            )
            response["Pragma"] = "no-cache"
            response["Expires"] = "0"
            logger.debug(f"Prevented caching of {request.path} during getData")

        return response


class TimezoneMiddleware(MiddlewareMixin):
    """Activate the browser's timezone for the current request.

    The timezone travels in the ``hf_timezone`` cookie, which a small script
    in ``index.html`` sets from ``Intl.DateTimeFormat().resolvedOptions().timeZone``.
    With ``USE_TZ = True`` template rendering of aware datetimes then happens
    in the browser's timezone; the fallback (no/unknown cookie) is the server
    default ``settings.TIME_ZONE``.

    The page cache is keyed per timezone: the request is tagged with a
    synthetic ``X-HF-Timezone`` header and the response carries
    ``Vary: X-HF-Timezone``, which the cache middlewares include in the cache
    key. Requests without the cookie (e.g. the getData cache warmup) share
    the default entry, so the warmup does not multiply.
    """

    def process_request(self, request):
        # index.html stores the cookie with encodeURIComponent — decode it here so
        # "Europe%2FBerlin" (real browsers) and "Europe/Berlin" (tests) both work
        tz_name = unquote(request.COOKIES.get(TIMEZONE_COOKIE_NAME, ""))
        request.META["HTTP_X_HF_TIMEZONE"] = tz_name
        if tz_name:
            try:
                timezone.activate(zoneinfo.ZoneInfo(tz_name))
            except Exception:
                logger.warning(
                    f"Unknown timezone '{tz_name}' requested; falling back to the server default."
                )
                timezone.deactivate()
        else:
            timezone.deactivate()
        return None

    def process_response(self, request, response):
        vary = response.headers.get("Vary", "")
        if "x-hf-timezone" not in vary.lower():
            response.headers["Vary"] = (
                f"{vary}, X-HF-Timezone" if vary else "X-HF-Timezone"
            )
        return response
