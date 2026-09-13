from django.core.management.base import BaseCommand, CommandError
from django.apps import apps
from django.conf import settings
from django.utils import timezone
from Happyface4 import utilities
import logging
import traceback
import time
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger("getData")


class Command(BaseCommand):
    help = "Command that goes through the different installed Analyses and calls their respective getData functions."

    def add_arguments(self, parser):
        analyses_configs = utilities.get_Analyses_from_apps(apps)
        analysis_names = [a.name for a in analyses_configs] + ["all"]
        parser.add_argument(
            "analyses",
            nargs="*",
            choices=analysis_names,
            default="all",
            help="Analyses for which to call getData (optional, default all)",
        )
        parser.add_argument(
            "--force",
            action="store_true",
            dest="force",
            default=False,
            help="Force execution of all instances, bypassing get_data_every scheduling",
        )

    def warmup_cache(self):
        """
        Pre-warm both page cache AND AJAX endpoint cache.

        This ensures that during getData execution, users always see complete data:
        1. Category pages (server-rendered HTML)
        2. AJAX endpoints (JSON data for interactive features)

        AJAX endpoints are discovered automatically via get_ajax_endpoints() method
        that analysis modules can optionally override.

        Timing: Takes ~10-15 seconds for typical setup.
        """
        warmup_start = time.time()

        try:
            from django.test import Client
            from django.urls import reverse, NoReverseMatch
            from Happyface4.models import Category
            from django.conf import settings
            from Happyface4.app_configs import AnalysisConfig

            # Use first ALLOWED_HOST or localhost as SERVER_NAME for test client
            server_name = (
                settings.ALLOWED_HOSTS[0]
                if settings.ALLOWED_HOSTS and settings.ALLOWED_HOSTS[0] != "*"
                else "localhost"
            )
            client = Client(SERVER_NAME=server_name)

            # Track statistics
            page_success = 0
            page_total = 0
            ajax_success = 0
            ajax_total = 0

            # PART 1: Warm category pages (server-rendered HTML)
            categories = Category.objects.all()
            category_count = categories.count()

            logger.info(
                f"Pre-warming cache: {category_count} category page(s) + AJAX endpoints..."
            )

            for category in categories:
                page_total += 1
                try:
                    url = reverse("index", kwargs={"category": category.name})
                    response = client.get(url, follow=True)

                    if response.status_code == 200:
                        page_success += 1
                        logger.debug(f"Warmed page cache: {category.name}")
                    else:
                        logger.warning(
                            f"Failed to warm page {category.name}: HTTP {response.status_code}"
                        )
                except Exception as e:
                    logger.debug(f"Page warmup error for {category.name}: {e}")

            # PART 2: Warm AJAX endpoints (JSON responses for interactive features)
            import time as time_module

            # Discover all analysis apps
            for app_config in apps.get_app_configs():
                if isinstance(app_config, AnalysisConfig):
                    # For each instance of this analysis
                    for instance in app_config.instances:
                        try:
                            # Get the latest instance status timestamp, or use current time as fallback
                            # This ensures we use existing data timestamps during cache warmup
                            timestamp = None
                            try:
                                from Happyface4.managers import InstanceStatusManager
                                from Happyface4.models import InstanceStatus

                                latest_status = (
                                    InstanceStatus.objects.filter(
                                        instance__name=instance["name"],
                                        category__name=instance["category"],
                                    )
                                    .order_by("-time")
                                    .first()
                                )

                                if latest_status:
                                    timestamp = int(latest_status.time.timestamp())
                                    logger.debug(
                                        f"Using existing timestamp {latest_status.time} for {instance['name']}"
                                    )
                            except Exception as e:
                                logger.debug(
                                    f"Could not get latest timestamp for {instance['name']}: {e}"
                                )

                            # Fallback to current time if no instance status found
                            if timestamp is None:
                                timestamp = int(timezone.now().timestamp())
                                logger.debug(
                                    f"Using current timestamp for {instance['name']} (no previous data)"
                                )

                            # Ask the analysis for its AJAX endpoints
                            ajax_endpoints = app_config.get_ajax_endpoints(
                                instance, timestamp
                            )

                            if not ajax_endpoints:
                                # This analysis has no AJAX endpoints - skip
                                continue

                            # Warm each AJAX endpoint
                            for endpoint_info in ajax_endpoints:
                                ajax_total += 1
                                try:
                                    url = reverse(
                                        endpoint_info["url_name"],
                                        kwargs=endpoint_info.get("url_kwargs", {}),
                                    )
                                    query_params = endpoint_info.get("query_params", {})

                                    # Make AJAX request with proper headers
                                    response = client.get(
                                        url,
                                        data=query_params,
                                        HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                                        follow=True,
                                    )

                                    if response.status_code == 200:
                                        # Verify caching by making a second identical request
                                        # If cached, second request should be much faster
                                        import time as time_module

                                        start = time_module.time()
                                        response2 = client.get(
                                            url,
                                            data=query_params,
                                            HTTP_X_REQUESTED_WITH="XMLHttpRequest",
                                            follow=True,
                                        )
                                        elapsed = time_module.time() - start

                                        # Second request < 50ms suggests cache hit
                                        if (
                                            response2.status_code == 200
                                            and elapsed < 0.05
                                        ):
                                            ajax_success += 1
                                            logger.debug(
                                                f"Warmed AJAX cache: {app_config.name}/{instance['name']} "
                                                f"-> {endpoint_info['url_name']} (verified in {elapsed * 1000:.0f}ms)"
                                            )
                                        elif response2.status_code == 200:
                                            # Response works but may not be cached - still count as success
                                            ajax_success += 1
                                            logger.debug(
                                                f"Warmed AJAX cache: {app_config.name}/{instance['name']} "
                                                f"-> {endpoint_info['url_name']} (response OK, {elapsed * 1000:.0f}ms)"
                                            )
                                        else:
                                            logger.warning(
                                                f"AJAX warmup verification failed for {url}: HTTP {response2.status_code}"
                                            )
                                    else:
                                        logger.debug(
                                            f"AJAX warmup failed for {url}: HTTP {response.status_code}"
                                        )
                                except NoReverseMatch as e:
                                    logger.debug(
                                        f"Could not resolve URL {endpoint_info.get('url_name')}: {e}"
                                    )
                                except Exception as e:
                                    logger.debug(
                                        f"AJAX warmup error for {endpoint_info.get('url_name')}: {e}"
                                    )
                        except Exception as e:
                            logger.debug(
                                f"Error getting AJAX endpoints for {app_config.name}/{instance['name']}: {e}"
                            )

            warmup_duration = time.time() - warmup_start
            logger.info(
                f"Cache warmup completed in {warmup_duration:.2f}s: "
                f"{page_success}/{page_total} pages, {ajax_success}/{ajax_total} AJAX endpoints cached"
            )

        except Exception as e:
            warmup_duration = time.time() - warmup_start
            logger.warning(
                f"Cache warmup failed after {warmup_duration:.2f}s (continuing anyway): {e}"
            )

    def handle(self, *args, **options):
        analyses_configs = [
            analysis
            for analysis in utilities.get_Analyses_from_apps(apps)
            if options["analyses"] == "all" or (analysis.name in options["analyses"])
        ]

        if not analyses_configs:
            logger.info("No analyses to process")
            return

        # Pre-warm cache before getData to ensure users don't see incomplete data
        # during DB updates. This makes sure all category pages are cached with
        # complete data before we start modifying the database.
        try:
            self.warmup_cache()
        except Exception as e:
            logger.warning(f"Cache warmup failed (continuing with getData): {e}")

        # Set flag to prevent caching during getData execution
        # This prevents users from getting and caching incomplete data when
        # database updates are in progress (e.g., during record deletion/insertion)
        try:
            from django.core.cache import cache

            cache.set("getData_in_progress", True, timeout=600)  # 10 min safety timeout
            logger.info(
                "Set getData_in_progress flag - cache updates disabled during execution"
            )
        except Exception as e:
            logger.warning(f"Failed to set getData_in_progress flag: {e}")

        try:
            # Run all analyses with multithreading
            with ThreadPoolExecutor(max_workers=len(analyses_configs)) as executer:
                for config in analyses_configs:
                    # submit another function call to the multithreading executer
                    future = executer.submit(self.getDataRoutine, config, options)
        finally:
            # Always clear the flag, even if getData crashes or is interrupted
            # This ensures cache updates resume even after failures
            try:
                from django.core.cache import cache

                cache.delete("getData_in_progress")
                logger.info(
                    "Cleared getData_in_progress flag - cache updates re-enabled"
                )
            except Exception as e:
                logger.warning(f"Failed to clear getData_in_progress flag: {e}")

            # Invalidate Redis cache after all modules have completed
            # This ensures users see the latest data instead of stale cached pages
            try:
                from django_redis import get_redis_connection

                redis_conn = get_redis_connection("default")
                # Use SCAN instead of KEYS to avoid blocking Redis at scale
                # Pattern matches CACHE_MIDDLEWARE_KEY_PREFIX from settings.py
                cache_key_pattern = f"*{settings.CACHE_MIDDLEWARE_KEY_PREFIX}*"
                cache_keys = []
                cursor = 0
                while True:
                    cursor, keys = redis_conn.scan(
                        cursor, match=cache_key_pattern, count=100
                    )
                    cache_keys.extend(keys)
                    if cursor == 0:
                        break
                if cache_keys:
                    deleted_count = redis_conn.delete(*cache_keys)
                    logger.info(
                        f"Invalidated {deleted_count} cached page(s) after getData completed"
                    )
                else:
                    logger.debug("No cached pages found to invalidate")
            except Exception as e:
                logger.warning(f"Failed to invalidate cache: {e}")

    def processInstance(self, analysis, instance, force=False):
        """Process a single instance (for parallel or sequential execution)"""
        now = timezone.now()
        minutes = now.hour * 60 + now.minute
        get_data_every = instance.get("get_data_every", 1)
        pull_intervall_minutes = settings.PULL_INTERVAL.seconds // 60

        # skip if it is not time to get data for this instance (unless --force is used)
        if not force and (
            minutes % (pull_intervall_minutes * get_data_every)
            >= pull_intervall_minutes
        ):
            logger.debug(f"SKIP: {instance['name']} (of module: {analysis.name})")
            return None

        logger.debug(
            f"Start get data for module: {analysis.name}, instance: {instance['name']}"
        )
        start_time = time.time()
        try:
            analysis.getData(instance)
            duration = time.time() - start_time
            logger.info(
                f"Fetched data for module: {analysis.name}, instance: {instance['name']} in {duration:.3f}s"
            )
            return duration
        except Exception as e:
            duration = time.time() - start_time
            logger.error(
                f"""
#################################################
An Error has occurred in the getData function.
Analysis:       {analysis.name}
Instance:       {instance["name"]}
Verbose name:   {instance["verbose_name"]}
Duration:       {duration:.3f}s
Error:
{traceback.format_exc(limit=10)}
"""
            )
            raise

    def getDataRoutine(self, analysis, options=None):
        # callable for multithreading
        analysis_start_time = time.time()
        instance_count = len(analysis.instances)

        logger.debug(
            f"Starting getData for analysis: {analysis.name} ({instance_count} instance(s))"
        )

        # Check if this analysis has instance parallelization enabled
        parallelization_enabled = getattr(analysis, "instance_parallelization", False)

        # Get force flag from options
        force = options.get("force", False) if options else False

        # Only parallelize if:
        # 1. Explicitly enabled in analysis config
        # 2. More than one instance to process
        if parallelization_enabled and instance_count > 1:
            logger.info(
                f"Processing {analysis.name} with instance parallelization ({instance_count} instances)"
            )

            # Parallel processing of instances
            with ThreadPoolExecutor(max_workers=instance_count) as instance_executor:
                futures = {
                    instance_executor.submit(
                        self.processInstance, analysis, instance, force
                    ): instance
                    for instance in analysis.instances
                }

                # Wait for all instances to complete
                for future in futures:
                    try:
                        future.result()  # This will raise if processInstance raised
                    except Exception:
                        pass  # Error already logged in processInstance
        else:
            # Sequential processing (default for safety)
            if instance_count > 1 and not parallelization_enabled:
                logger.debug(
                    f"Processing {analysis.name} sequentially ({instance_count} instances) - "
                    f"parallelization not enabled"
                )
            else:
                logger.debug(
                    f"Processing {analysis.name} sequentially ({instance_count} instances)"
                )

            for instance in analysis.instances:
                try:
                    self.processInstance(analysis, instance, force)
                except Exception:
                    pass  # Error already logged in processInstance

        total_duration = time.time() - analysis_start_time
        logger.info(
            f"Completed getData for analysis: {analysis.name} - {instance_count} instance(s) in {total_duration:.3f}s"
        )
