import zoneinfo

import pytest
from django.test import Client
from django.utils import timezone
from django.utils.formats import localize
from Happyface4.middleware import TIMEZONE_COOKIE_NAME

# ---------------------------------------------------------------------------
# TimezoneMiddleware
# ---------------------------------------------------------------------------


def _localized_time(client_time):
    now = timezone.now()
    return localize(timezone.localtime(now, zoneinfo.ZoneInfo(client_time)))


@pytest.mark.django_db
class TestTimezoneMiddleware:
    def test_default_response_carries_vary_header(self, db):
        resp = Client().get("/")
        assert resp.status_code == 200
        vary = resp.headers.get("Vary", "")
        assert "x-hf-timezone" in vary.lower()

    def test_browser_timezone_renders_localized(self, db):
        client = Client()
        client.cookies[TIMEZONE_COOKIE_NAME] = "America/New_York"
        content = client.get("/").content.decode()
        assert _localized_time("America/New_York") in content

    def test_different_timezones_render_differently(self, db):
        ny = _localized_time("America/New_York")
        berlin = _localized_time("Europe/Berlin")
        assert ny != berlin  # sanity: the two zones differ for 'now'

        client = Client()
        client.cookies[TIMEZONE_COOKIE_NAME] = "America/New_York"
        assert ny in client.get("/").content.decode()

        client2 = Client()
        client2.cookies[TIMEZONE_COOKIE_NAME] = "Europe/Berlin"
        assert berlin in client2.get("/").content.decode()
        assert ny not in client2.get("/").content.decode()

    def test_url_encoded_cookie_activates_timezone(self, db):
        # Browsers store the cookie URL-encoded; the middleware decodes it.
        client = Client()
        client.cookies[TIMEZONE_COOKIE_NAME] = "Europe%2FBerlin"
        content = client.get("/").content.decode()
        assert _localized_time("Europe/Berlin") in content
        assert _localized_time("America/New_York") not in content

    def test_unknown_timezone_falls_back_to_server_default(self, db):
        client = Client()
        client.cookies[TIMEZONE_COOKIE_NAME] = "Not/AZone"
        resp = client.get("/")
        assert resp.status_code == 200
        assert _localized_time("Europe/Berlin") in resp.content.decode()


# ---------------------------------------------------------------------------
# Overview sorting through the home view
# ---------------------------------------------------------------------------


@pytest.mark.django_db
class TestOverviewSortingView:
    def test_default_and_status_sort_both_render(self, db):
        client = Client()
        resp_default = client.get("/")
        assert resp_default.status_code == 200

        resp_status = client.get("/?sort=status")
        assert resp_status.status_code == 200
        assert "Sort:" in resp_status.content.decode()
