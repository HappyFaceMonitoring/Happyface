import datetime

import pytest
from django.conf import settings
from django.template import loader
from django.utils import timezone
from Happyface4.models import InstanceStatus
from Happyface4.status import STATUS
from Happyface4.utilities import DummyInstanceStatus

from .helpers import DEFAULT_INSTANCE, instantiate, make_analysis_config

# ---------------------------------------------------------------------------
# AnalysisConfig.__init__ (name normalization + instance defaults)
# ---------------------------------------------------------------------------


class TestInit:
    def test_normalizes_names(self):
        cfg = instantiate(
            make_analysis_config(
                name="My Dummy Analysis", instances=[dict(DEFAULT_INSTANCE)]
            )
        )
        # the analysis name becomes the (identifier-safe) app name, normalized
        # to lowercase without spaces by AnalysisConfig.__init__
        assert cfg.name == "mydummyanalysis"

    def test_fills_missing_instance_defaults(self):
        instance = {
            "name": "My Instance",
            "source": "https://example.com",
            "category": "Stuff",
        }
        cfg = instantiate(make_analysis_config(instances=[instance]))
        inst = cfg.instances[0]
        assert inst["name"] == "my_instance"
        assert inst["verbose_name"] == "My instance"
        # only the instance name is normalized, not the category
        assert inst["category"] == "Stuff"
        assert inst["dt"] == settings.PULL_INTERVAL
        assert inst["description"] == "There is no description available yet."
        assert inst["template"] == "dummy/dummy.html"
        assert inst["get_data_every"] == 1

    def test_missing_source_raises(self):
        with pytest.raises(NotImplementedError):
            instantiate(make_analysis_config(instances=[{"name": "no source"}]))

    def test_instance_without_name_uses_index(self):
        cfg = instantiate(
            make_analysis_config(instances=[{"source": "https://example.com"}])
        )
        assert cfg.instances[0]["name"] == "dummy_0"

    def test_instance_parallelization_default_false(self):
        cfg = instantiate(make_analysis_config())
        assert cfg.instance_parallelization is False


# ---------------------------------------------------------------------------
# getData
# ---------------------------------------------------------------------------


class TestGetData:
    def test_saves_status_from_save_data_to_db(self, db):
        cfg = instantiate(make_analysis_config())
        cfg.getData(cfg.instances[0])
        row = InstanceStatus.objects.get()
        assert row.status == STATUS.OK
        assert row.instance.name == cfg.instances[0]["name"]
        assert row.category.name == cfg.instances[0]["category"]

    def test_no_data_leads_to_technical_issue(self, db):
        cfg = instantiate(
            make_analysis_config(extract_data_from_url=lambda self, instance: None)
        )
        cfg.getData(cfg.instances[0])
        row = InstanceStatus.objects.get()
        assert row.status == STATUS.TECHNICAL_ISSUE

    def test_no_status_means_no_save(self, db):
        cfg = instantiate(
            make_analysis_config(
                save_data_to_db=lambda self, data, instance: (None, None)
            )
        )
        cfg.getData(cfg.instances[0])
        assert InstanceStatus.objects.count() == 0


# ---------------------------------------------------------------------------
# builddiv (8-step lookback, status resolution, old-data warning)
# ---------------------------------------------------------------------------


class FakeTemplate:
    """Records the rendered context instead of actually rendering."""

    def __init__(self):
        self.context = None

    def render(self, context, request=None):
        self.context = context
        return "rendered"


@pytest.fixture
def template_monkey(monkeypatch):
    fake = FakeTemplate()
    monkeypatch.setattr(loader, "get_template", lambda name: fake)
    return fake


class TestBuilddiv:
    def test_fresh_data_ok_status(self, rf, template_monkey, dummy_status):
        def retrieve(self, instance, time_of_readout, dt):
            return {"value": 1}, time_of_readout

        cfg = instantiate(
            make_analysis_config(
                retrieve_data_from_db=retrieve,
                get_instance_status=lambda self, instance, time, time_range=None: (
                    dummy_status(STATUS.OK)
                ),
            )
        )
        t = timezone.now()
        div = cfg.builddiv(t, cfg.instances[0], rf.get("/"))
        assert div == "rendered"
        context = template_monkey.context
        assert context["status"] == STATUS.OK
        assert context["old_data_warning"] is None
        assert context["data"] == {"value": 1}
        assert context["timestamp"] is not None
        assert context["analysis_name"] == "dummy"
        assert context["data_sources"] == ["https://example.com"]

    def test_no_data_after_8_steps_technical_issue(self, rf, template_monkey):
        cfg = instantiate(make_analysis_config())  # retrieve returns (None, None)
        t = timezone.now()
        cfg.builddiv(t, cfg.instances[0], rf.get("/"))
        context = template_monkey.context
        assert context["status"] == STATUS.TECHNICAL_ISSUE
        assert context["old_data_warning"] is None
        assert context["data"] is None

    def test_old_data_after_steps_warns(self, rf, template_monkey):
        calls = {"n": 0}

        def retrieve(self, instance, time_of_readout, dt):
            calls["n"] += 1
            if calls["n"] >= 3:
                return {"value": 1}, time_of_readout
            return None, None

        cfg = instantiate(make_analysis_config(retrieve_data_from_db=retrieve))
        t = timezone.now()
        cfg.builddiv(t, cfg.instances[0], rf.get("/"))
        context = template_monkey.context
        assert context["status"] == STATUS.WARNING
        assert context["old_data_warning"] == {"hours": 0, "min": 30}

    def test_is_info_instance_gets_info_status(self, rf, template_monkey):
        def retrieve(self, instance, time_of_readout, dt):
            return {"value": 1}, time_of_readout

        instance = {**DEFAULT_INSTANCE, "is_info": True}
        cfg = instantiate(
            make_analysis_config(instances=[instance], retrieve_data_from_db=retrieve)
        )
        cfg.builddiv(timezone.now(), cfg.instances[0], rf.get("/"))
        assert template_monkey.context["status"] == STATUS.INFO

    def test_client_side_data_skips_lookback(self, rf, template_monkey, dummy_status):
        calls = {"n": 0}

        def retrieve(self, instance, time_of_readout, dt):
            calls["n"] += 1
            return None, time_of_readout

        cfg = instantiate(
            make_analysis_config(
                retrieve_data_from_db=retrieve,
                get_instance_status=lambda self, instance, time, time_range=None: (
                    dummy_status(STATUS.OK)
                ),
                db_data_required=False,
            )
        )
        t = timezone.now()
        div = cfg.builddiv(t, cfg.instances[0], rf.get("/"))
        assert div == "rendered"
        context = template_monkey.context
        assert calls["n"] == 0
        assert context["status"] == STATUS.OK
        assert context["old_data_warning"] is None
        assert context["data"] is True
        assert context["timestamp"] == t

    def test_client_side_data_is_info_gets_info(self, rf, template_monkey):
        instance = {**DEFAULT_INSTANCE, "is_info": True}
        cfg = instantiate(
            make_analysis_config(instances=[instance], db_data_required=False)
        )
        cfg.builddiv(timezone.now(), cfg.instances[0], rf.get("/"))
        assert template_monkey.context["status"] == STATUS.INFO


# ---------------------------------------------------------------------------
# get_instance_status / get_ajax_endpoints
# ---------------------------------------------------------------------------


class TestGetInstanceStatus:
    def test_returns_queryset_within_range(self, db):
        now = timezone.now()
        instance = {**DEFAULT_INSTANCE, "category": "Batch System"}
        cfg = instantiate(make_analysis_config(instances=[instance]))
        InstanceStatus.objects.update_or_create(
            time=now,
            instance=instance["name"],
            category=instance["category"],
            status=STATUS.OK,
        )
        result = cfg.get_instance_status(
            instance, time=now, time_range=datetime.timedelta(minutes=15)
        )
        assert result.count() == 1
        assert result.first().status == STATUS.OK

    def test_missing_status_returns_dummy(self, db):
        instance = dict(DEFAULT_INSTANCE)
        cfg = instantiate(make_analysis_config(instances=[instance]))
        result = cfg.get_instance_status(instance, time=timezone.now())
        assert isinstance(result, DummyInstanceStatus)
        assert result.status == STATUS.TECHNICAL_ISSUE

    def test_time_range_defaults_to_get_data_every_times_pull_interval(self, db):
        instance = {**DEFAULT_INSTANCE, "get_data_every": 2}
        cfg = instantiate(make_analysis_config(instances=[instance]))
        now = timezone.now()
        # status at boundary inside the enlarged window (2 * 15 min)
        InstanceStatus.objects.update_or_create(
            time=now - datetime.timedelta(minutes=25),
            instance=instance["name"],
            category=instance["category"],
            status=STATUS.WARNING,
        )
        result = cfg.get_instance_status(instance, time=now)
        assert result.count() == 1

    def test_overview_range_extended_by_one_fetch_period(self, db):
        """The overview grid head needs the row just before the window
        start: a status older than the requested range but within one
        fetch period (PULL_INTERVAL * get_data_every) must be included."""
        now = timezone.now()
        instance = {**DEFAULT_INSTANCE, "get_data_every": 4}
        cfg = instantiate(make_analysis_config(instances=[instance]))
        # 30 min below the requested 24 h edge, inside 24 h + 1 h fetch period
        edge = now - datetime.timedelta(hours=24, minutes=30)
        InstanceStatus.objects.update_or_create(
            time=edge,
            instance=instance["name"],
            category=instance["category"],
            status=STATUS.OK,
        )
        result = cfg.get_instance_status(
            instance, time=now, time_range=datetime.timedelta(hours=24)
        )
        assert result.count() == 1

    def test_overview_range_extension_stays_within_one_fetch_period(self, db):
        now = timezone.now()
        instance = {**DEFAULT_INSTANCE, "get_data_every": 1}
        cfg = instantiate(make_analysis_config(instances=[instance]))
        # 30 min below the requested edge, beyond 24 h + one 15 min period
        edge = now - datetime.timedelta(hours=24, minutes=30)
        InstanceStatus.objects.update_or_create(
            time=edge,
            instance=instance["name"],
            category=instance["category"],
            status=STATUS.OK,
        )
        result = cfg.get_instance_status(
            instance, time=now, time_range=datetime.timedelta(hours=24)
        )
        assert isinstance(result, DummyInstanceStatus) or result.count() == 0


class TestGetAjaxEndpoints:
    def test_returns_empty_by_default(self):
        cfg = instantiate(make_analysis_config())
        assert cfg.get_ajax_endpoints(cfg.instances[0], timestamp=123) == []


class TestGetInstanceStatusLegacyRange:
    def test_int_time_range_does_not_raise_type_error(self, db):
        """builddiv calls get_instance_status without an explicit range and
        module overrides default to ``time_range=1`` (an int). The range
        guard must treat any non-timedelta as "not specified" instead of
        comparing ``int <= timedelta`` (TypeError)."""
        instance = dict(DEFAULT_INSTANCE)
        cfg = instantiate(make_analysis_config(instances=[instance]))
        result = cfg.get_instance_status(instance, time=timezone.now(), time_range=1)
        assert isinstance(result, DummyInstanceStatus)
        assert result.status == STATUS.TECHNICAL_ISSUE
