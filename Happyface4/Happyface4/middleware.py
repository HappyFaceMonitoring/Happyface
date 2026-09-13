"""
Custom middleware for HappyFace4.

ConditionalCacheMiddleware: Prevents cache updates during getData execution
to avoid caching incomplete data when database updates are in progress.
"""

from django.core.cache import cache
from django.utils.deprecation import MiddlewareMixin
import logging

logger = logging.getLogger("Happyface4")


class ConditionalCacheMiddleware(MiddlewareMixin):
    """
    Prevents cache updates during getData execution.

    When getData is running, database updates may be in progress (deleting old
    records and inserting new ones). To prevent users from seeing and caching
    incomplete data, this middleware:

    1. Checks for 'getData_in_progress' flag in Redis before each request
    2. If flag is set, disables cache updates for that request
    3. User still gets served from existing cache (stale but complete data)
    4. After getData completes, old cache is invalidated and fresh data cached

    This ensures users always see complete datasets, never partial data during
    database updates.
    """

    def process_request(self, request):
        """
        Check if getData is currently running.
        If so, mark this request to skip cache updates.
        """
        try:
            if cache.get("getData_in_progress"):
                # Disable cache update for this request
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
        If getData is running, add headers to prevent caching this response.
        This works with UpdateCacheMiddleware to skip cache storage.
        """
        if getattr(request, "_cache_update_disabled", False):
            # Tell Django's UpdateCacheMiddleware not to cache this response
            # Must include 'private' as that's what Django's cache middleware checks
            response["Cache-Control"] = "private, no-cache, no-store, must-revalidate"
            response["Pragma"] = "no-cache"
            response["Expires"] = "0"
            logger.debug(f"Prevented caching of {request.path} during getData")

        return response
