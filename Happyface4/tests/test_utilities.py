import datetime
import types

from django.conf import settings
from django.utils import timezone
from Happyface4.models import InstanceStatus
from Happyface4.status import STATUS

from Happyface4 import utilities as ut

from .helpers import DEFAULT_INSTANCE

# ---------------------------------------------------------------------------
# DummyInstanceStatus / CategoryNav / InstanceNav
# ---------------------------------------------------------------------------


class TestDummyInstanceStatus:
    def test_len_and_iteration(self, dummy_status):
        dummy = dummy_status()
        assert len(dummy) == 1
        assert list(dummy) == [dummy]

    def test_latest_and_last_return_self(self, dummy_status):
        dummy = dummy_status()
        assert dummy.latest("time") is dummy
        assert dummy.last() is dummy


class TestCategoryNav:
    def test_latest_status_is_worst(self, dummy_status):
        cat = ut.CategoryNav(
            "Batch System",
            ut.InstanceNav("a", "A", dummy_status(STATUS.WARNING)),
        )
        cat.instances.append(ut.InstanceNav("b", "B", dummy_status(STATUS.CRITICAL)))
        assert cat.latest_status() == STATUS.CRITICAL

    def test_statuses_list_takes_worst_status_per_timepoint(self, dummy_status):
        t0 = timezone.now()
        # instance a: two statuses, instance b: one status far in the past
        cat = ut.CategoryNav(
            "Batch System",
            ut.InstanceNav(
                "a",
                "A",
                [
                    dummy_status(STATUS.OK, t0),
                    dummy_status(STATUS.WARNING, t0 - datetime.timedelta(minutes=30)),
                ],
            ),
        )
        cat.instances.append(
            ut.InstanceNav(
                "b",
                "B",
                [dummy_status(STATUS.OK, t0 - datetime.timedelta(minutes=15))],
            )
        )
        result = cat.statuses_list()
        # status at t0: both instances contribute — b via its nearest status
        # (t0-15min, OK) — so the worst is OK
        status_at_t0 = next(s for s in result if s["time"] == t0)
        assert status_at_t0["status"] == STATUS.OK
        # status at t0-30min: both instances contribute; worst wins
        status_at_t_minus_30 = next(
            s for s in result if s["time"] == t0 - datetime.timedelta(minutes=30)
        )
        assert status_at_t_minus_30["status"] == STATUS.WARNING

    def test_statuses_list_handles_dummy_instances(self, dummy_status):
        t0 = timezone.now()
        cat = ut.CategoryNav(
            "Batch System",
            ut.InstanceNav("a", "A", dummy_status(STATUS.WARNING, t0)),
        )
        cat.instances.append(ut.InstanceNav("b", "B", [dummy_status(STATUS.OK, t0)]))
        for entry in cat.statuses_list():
            assert entry["status"] in (STATUS.WARNING, STATUS.OK)


class TestInstanceNav:
    def test_latest_status_returns_newest(self, db):
        now = timezone.now()
        InstanceStatus.objects.update_or_create(
            time=now - datetime.timedelta(minutes=10),
            instance="example",
            category="Batch System",
            status=STATUS.OK,
        )
        InstanceStatus.objects.update_or_create(
            time=now,
            instance="example",
            category="Batch System",
            status=STATUS.CRITICAL,
        )
        statuses = InstanceStatus.objects.filter(
            instance__name="example", category__name="Batch System"
        )
        nav = ut.InstanceNav("example", "Example", statuses)
        assert nav.latest_status() == STATUS.CRITICAL


# ---------------------------------------------------------------------------
# extract_time_from_request
# ---------------------------------------------------------------------------


class TestExtractTimeFromRequest:
    def test_valid_get_request(self, rf):
        request = rf.get("/", {"date": "2026-09-18", "time": "10:30"})
        link_date, request_time, form, reload = ut.extract_time_from_request(request)
        expected = timezone.make_aware(datetime.datetime(2026, 9, 18, 10, 30))
        assert link_date == expected
        assert request_time == expected
        assert reload is False
        assert form.is_valid()

    def test_reload_true_uses_now(self, rf):
        request = rf.get("/", {"reload": "true"})
        before = timezone.localtime(timezone.now()).replace(second=0, microsecond=0)
        link_date, request_time, form, reload = ut.extract_time_from_request(request)
        assert link_date is None
        assert reload is True
        assert request_time >= before

    def test_missing_params_falls_back_to_now(self, rf):
        request = rf.get("/")
        link_date, request_time, form, reload = ut.extract_time_from_request(request)
        assert link_date is None
        assert reload is False
        assert request_time <= timezone.localtime(timezone.now())

    def test_invalid_params_falls_back_to_now(self, rf):
        request = rf.get("/", {"date": "not-a-date", "time": "10:30"})
        link_date, request_time, form, reload = ut.extract_time_from_request(request)
        assert link_date is None
        assert reload is False
        # the fallback rebinds the form with the current (valid) date/time
        assert form.is_valid()


# ---------------------------------------------------------------------------
# get_Analyses_from_apps / get_apps_with_instances_in_category
# ---------------------------------------------------------------------------


def test_get_analyses_from_apps_filters_by_analyses_dir():
    # with the core-only test settings no analysis app lives in ANALYSES_DIR
    from django.apps import apps

    assert ut.get_Analyses_from_apps(apps) == []


class TestGetAppsWithInstancesInCategory:
    def test_matching_category(self):
        class FakeApp:
            instances = [
                {**DEFAULT_INSTANCE, "category": "Batch System"},
                {**DEFAULT_INSTANCE, "category": "Other"},
            ]

        result = ut.get_apps_with_instances_in_category([FakeApp], "Batch System")
        assert len(result) == 1
        app, instances = result[0]
        assert app is FakeApp
        assert len(instances) == 1
        assert instances[0]["category"] == "Batch System"

    def test_no_match_returns_empty(self):
        class FakeApp:
            instances = [{**DEFAULT_INSTANCE, "category": "Other"}]

        assert ut.get_apps_with_instances_in_category([FakeApp], "Missing") == []


# ---------------------------------------------------------------------------
# render_instances
# ---------------------------------------------------------------------------


def _fake_config(instances):
    class FakeConfig:
        def __init__(self, instances):
            self.instances = instances

        def builddiv(self, time, instance, request):
            return instance["name"]

    return FakeConfig(instances)


class TestRenderInstances:
    def test_orders_by_order_and_negative_last(self, rf):
        instances = [
            {"name": "b", "category": "Cat", "order": 2},
            {"name": "a", "category": "Cat"},
            {"name": "d", "category": "Cat", "order": 0},
            {"name": "c", "category": "Cat", "order": -1},
        ]
        divs = ut.render_instances(
            [_fake_config(instances)], "Cat", timezone.now(), rf.get("/")
        )
        # orders [2, 4, 0, 4] -> sorted: 0(d), 2(b), then the two -1/unspecified
        # (ties broken by div name: "a" before "c"); the implementation returns
        # a tuple for non-empty results
        assert divs == ("d", "b", "a", "c")

    def test_empty_category_returns_empty_list(self, rf):
        config = _fake_config([{**DEFAULT_INSTANCE, "category": "Other"}])
        assert (
            ut.render_instances([config], "Missing", timezone.now(), rf.get("/")) == []
        )


# ---------------------------------------------------------------------------
# get_statuses_of_instances
# ---------------------------------------------------------------------------


class TestGetStatusesOfInstances:
    def test_groups_by_category_and_sorts(self, dummy_status, db):
        class FakeApp:
            def __init__(self, instances):
                self.instances = instances

            def get_instance_status(self, instance, time, time_range):
                return dummy_status(STATUS.OK)

        app = FakeApp(
            [
                {
                    **DEFAULT_INSTANCE,
                    "name": "zeta",
                    "category": "Zeta",
                    "verbose_name": "Zeta Instance",
                    "order": -1,
                },
                {
                    **DEFAULT_INSTANCE,
                    "name": "alpha",
                    "category": "Alpha",
                    "verbose_name": "Alpha Instance",
                    "order": 0,
                },
            ]
        )
        categories = ut.get_statuses_of_instances(
            [app], timezone.now(), datetime.timedelta(hours=24)
        )
        # categories sorted case-insensitively by name
        assert [c.name for c in categories] == ["Alpha", "Zeta"]
        assert [i.name for i in categories[1].instances] == ["zeta"]

    def test_is_info_instances_use_info_status(self, dummy_status, db):
        class FakeApp:
            def __init__(self, instances):
                self.instances = instances

            def get_instance_status(self, instance, time, time_range):
                return dummy_status(STATUS.OK)

        app = FakeApp(
            [
                {
                    **DEFAULT_INSTANCE,
                    "name": "info_inst",
                    "category": "Info",
                    "is_info": True,
                },
            ]
        )
        categories = ut.get_statuses_of_instances(
            [app], timezone.now(), datetime.timedelta(hours=24)
        )
        assert categories[0].instances[0].latest_status() == STATUS.INFO

    def test_is_info_instances_get_full_timestep_series(self, dummy_status, db):
        class FakeApp:
            def __init__(self, instances):
                self.instances = instances

            def get_instance_status(self, instance, time, time_range):
                return dummy_status(STATUS.OK)

        now = timezone.now()
        app = FakeApp(
            [
                {
                    **DEFAULT_INSTANCE,
                    "name": "info_inst",
                    "category": "Info",
                    "is_info": True,
                },
            ]
        )
        categories = ut.get_statuses_of_instances(
            [app], now, datetime.timedelta(hours=24)
        )
        status = categories[0].instances[0].status
        # one bar per PULL_INTERVAL over the requested range, like real instances
        expected = int(datetime.timedelta(hours=24) / settings.PULL_INTERVAL)
        assert len(status) == expected
        # chronological ascending, newest last, all INFO
        assert status[0].time < status[-1].time
        assert status[-1].time == now
        assert all(s.status == STATUS.INFO for s in status)
        # QuerySet-mimicking accessors
        assert status.latest("time") is status[-1]
        assert status.last() is status[-1]

    def test_missing_get_instance_status_becomes_technical_issue(self, db):
        class BrokenApp:
            def __init__(self, instances):
                self.instances = instances

            # no get_instance_status -> DummyInstanceStatus with TECHNICAL_ISSUE

        app = BrokenApp([dict(DEFAULT_INSTANCE)])
        categories = ut.get_statuses_of_instances(
            [app], timezone.now(), datetime.timedelta(hours=24)
        )
        assert categories[0].instances[0].latest_status() == STATUS.TECHNICAL_ISSUE
        # technical-issue placeholders are spread over the range as well
        status = categories[0].instances[0].status
        expected = int(datetime.timedelta(hours=24) / settings.PULL_INTERVAL)
        assert len(status) == expected
        assert all(s.status == STATUS.TECHNICAL_ISSUE for s in status)

    def test_dummy_series_anchored_to_data_grid_and_slot_stable(self, dummy_status, db):
        # stored getData cycle grid (newest cycle `base`, 10-minute spacing)
        base = timezone.now().replace(microsecond=0)
        for k in range(5):
            InstanceStatus.objects.update_or_create(
                time=base - datetime.timedelta(minutes=10 * k),
                instance="grid_instance",
                category="Batch System",
                status=STATUS.OK,
            )

        class FakeApp:
            def __init__(self, instances):
                self.instances = instances

            def get_instance_status(self, instance, time, time_range):
                return dummy_status(STATUS.INFO)

        app = FakeApp(
            [
                {
                    **DEFAULT_INSTANCE,
                    "name": "info_inst",
                    "category": "Info",
                    "is_info": True,
                },
            ]
        )
        # two overlapping requests inside the same inter-cycle gap
        # (base - 10min .. base): the anchor must be the last REAL cycle,
        # identical for both, not the (shifted) request time
        t1 = base - datetime.timedelta(minutes=4)
        t2 = base - datetime.timedelta(minutes=2)
        expected_anchor = base - datetime.timedelta(minutes=10)
        s1 = ut.get_statuses_of_instances([app], t1, datetime.timedelta(hours=24))
        s2 = ut.get_statuses_of_instances([app], t2, datetime.timedelta(hours=24))
        series1 = s1[0].instances[0].status
        series2 = s2[0].instances[0].status
        assert series1[-1].time == expected_anchor
        assert series2[-1].time == expected_anchor
        assert series1[-1].time != t1
        assert series2[-1].time != t2
        assert [b.time for b in series1] == [b.time for b in series2]


class TestExpandDummyStatus:
    def test_expands_to_timestep_grid(self, dummy_status):
        now = timezone.now()
        time_range = settings.OVERVIEW_RANGE  # PULL_INTERVAL * 96
        series = ut.expand_dummy_status(
            dummy_status(STATUS.INFO), now, time_range, dict(DEFAULT_INSTANCE)
        )
        steps = int(time_range / settings.PULL_INTERVAL)
        assert len(series) == steps
        # chronological ascending, newest last
        assert series[0].time < series[-1].time
        assert series[-1].time == now
        assert all(s.status == STATUS.INFO for s in series)
        assert series.latest("time") is series[-1]
        assert series.last() is series[-1]

    def test_respects_get_data_every(self, dummy_status):
        now = timezone.now()
        time_range = settings.PULL_INTERVAL * 8
        series = ut.expand_dummy_status(
            dummy_status(STATUS.TECHNICAL_ISSUE),
            now,
            time_range,
            {**DEFAULT_INSTANCE, "get_data_every": 2},
        )
        assert len(series) == 4
        assert all(s.status == STATUS.TECHNICAL_ISSUE for s in series)

    def test_range_without_step_yields_single(self, dummy_status):
        now = timezone.now()
        series = ut.expand_dummy_status(
            dummy_status(STATUS.INFO), now, None, dict(DEFAULT_INSTANCE)
        )
        assert len(series) == 1
        assert series[0].time == now

    def test_anchor_shifts_grid_to_data_times(self, dummy_status):
        now = timezone.now()
        anchor = now - datetime.timedelta(minutes=7)
        series = ut.expand_dummy_status(
            dummy_status(STATUS.INFO),
            now,
            settings.PULL_INTERVAL * 4,
            dict(DEFAULT_INSTANCE),
            anchor=anchor,
        )
        assert series[-1].time == anchor
        assert series[0].time == anchor - settings.PULL_INTERVAL * 3
        assert all(s.status == STATUS.INFO for s in series)


class TestSortCategories:
    def _cat(self, name, status, dummy_status):
        return ut.CategoryNav(name, ut.InstanceNav(name, name, dummy_status(status)))

    def test_default_is_alphabetical(self, dummy_status):
        cats = [
            self._cat("charlie", STATUS.OK, dummy_status),
            self._cat("alpha", STATUS.CRITICAL, dummy_status),
        ]
        out = ut.sort_categories(cats)
        assert [c.name for c in out] == ["alpha", "charlie"]

    def test_status_sorts_worst_first(self, dummy_status):
        cats = [
            self._cat("ok_cat", STATUS.OK, dummy_status),
            self._cat("crit_cat", STATUS.CRITICAL, dummy_status),
            self._cat("warn_cat", STATUS.WARNING, dummy_status),
            self._cat("info_cat", STATUS.INFO, dummy_status),
            self._cat("tech_cat", STATUS.TECHNICAL_ISSUE, dummy_status),
        ]
        out = ut.sort_categories(cats, "status")
        assert [c.name for c in out] == [
            "crit_cat",
            "warn_cat",
            "tech_cat",
            "ok_cat",
            "info_cat",
        ]

    def test_status_ties_broken_alphabetically(self, dummy_status):
        cats = [
            self._cat("bravo", STATUS.WARNING, dummy_status),
            self._cat("alpha", STATUS.WARNING, dummy_status),
        ]
        out = ut.sort_categories(cats, "status")
        assert [c.name for c in out] == ["alpha", "bravo"]

    def test_input_list_not_mutated(self, dummy_status):
        cats = [
            self._cat("b", STATUS.OK, dummy_status),
            self._cat("a", STATUS.OK, dummy_status),
        ]
        out = ut.sort_categories(cats, "status")
        assert [c.name for c in cats] == ["b", "a"]
        assert [c.name for c in out] == ["a", "b"]


# ---------------------------------------------------------------------------
# Fixed-slot overview grid
# ---------------------------------------------------------------------------


class TestBuildOverviewGrid:
    def _instance(self, name, status_obj, verbose_name=None):
        return ut.InstanceNav(name, verbose_name or name, status_obj)

    def test_fixed_slot_count_and_chronological_slots(self, dummy_status, db):
        now = timezone.now()
        cat = ut.CategoryNav("C", self._instance("i", dummy_status(STATUS.OK)))
        grid = ut.build_overview_grid([cat], now)
        slots = grid[0]["slots"]
        expected = int(settings.OVERVIEW_RANGE / settings.PULL_INTERVAL)
        assert len(slots) == expected
        assert len(grid[0]["instances"][0]["slots"]) == expected
        # chronological ascending, newest slot at or before `now`
        assert slots[0]["time"] < slots[-1]["time"]
        assert slots[-1]["time"] <= now

    def test_anchor_is_globally_newest_stored_cycle(self, dummy_status, db):
        base = timezone.now().replace(second=0, microsecond=0)
        minutes = int(settings.PULL_INTERVAL.total_seconds() // 60)
        base = base.replace(minute=(base.minute // minutes) * minutes)
        for k in range(3):
            InstanceStatus.objects.update_or_create(
                time=base - datetime.timedelta(minutes=10 * k),
                instance="grid_inst",
                category="Batch System",
                status=STATUS.OK,
            )
        cat = ut.CategoryNav("C", self._instance("i", dummy_status(STATUS.OK)))
        # request time between cycles: the grid must anchor at the last
        # cycle (snapped onto the slot lattice), not at the request time
        grid = ut.build_overview_grid([cat], base - datetime.timedelta(minutes=4))
        assert grid[0]["slots"][-1]["time"] == base - datetime.timedelta(minutes=15)

    def test_auto_anchor_snapped_to_lattice(self, db):
        """The slot lattice uses quarter-hour boundaries rather than the
        newest stored status's minute offset."""
        minutes = int(settings.PULL_INTERVAL.total_seconds() // 60)
        now = timezone.now().replace(second=23, microsecond=0)
        drifted = now.replace(minute=(now.minute // minutes) * minutes + 7)
        if drifted >= now:
            drifted -= settings.PULL_INTERVAL
        InstanceStatus.objects.update_or_create(
            time=drifted,
            instance="grid_inst",
            category="Batch System",
            status=STATUS.OK,
        )
        cat = ut.CategoryNav(
            "C",
            self._instance(
                "i", [types.SimpleNamespace(time=drifted, status=STATUS.OK)]
            ),
        )
        grid = ut.build_overview_grid([cat], now)
        slots = grid[0]["slots"]
        for slot in slots:
            assert slot["time"].minute % minutes == 0
            assert slot["time"].second == 0
            assert slot["time"].microsecond == 0
        assert slots[-1]["time"] <= now
        # the drifted DB row is the nearest stored status to the anchor
        # slot (7 min after the lattice point, within half a step), so
        # the last slot must carry it with its own time as the link
        assert slots[-1]["status"] == STATUS.OK
        assert slots[-1]["link_time"] == drifted

    def test_stored_rows_mapped_to_nearest_slot_with_nearest_links(
        self, dummy_status, db
    ):
        step_min = int(settings.PULL_INTERVAL.total_seconds() // 60)
        anchor = timezone.now().replace(second=0, microsecond=0)
        anchor = anchor.replace(minute=anchor.minute - anchor.minute % step_min)
        # two stored cycles 45 and 15 minutes before the anchor; the slot
        # in between (30 minutes before) has no row
        t_old = anchor - datetime.timedelta(minutes=45)
        t_new = anchor - datetime.timedelta(minutes=15)

        class FakeQS(list):
            pass

        rows = [
            types.SimpleNamespace(time=t_old, status=STATUS.WARNING),
            types.SimpleNamespace(time=t_new, status=STATUS.CRITICAL),
        ]
        inst = self._instance("inst", FakeQS(rows))
        cat = ut.CategoryNav("C", inst)
        grid = ut.build_overview_grid([cat], anchor)
        slots = grid[0]["instances"][0]["slots"]
        idx_old = (
            t_old - (anchor - (len(slots) - 1) * settings.PULL_INTERVAL)
        ) // settings.PULL_INTERVAL
        idx_new = (
            t_new - (anchor - (len(slots) - 1) * settings.PULL_INTERVAL)
        ) // settings.PULL_INTERVAL
        assert slots[int(idx_old)]["status"] == STATUS.WARNING
        assert slots[int(idx_new)]["status"] == STATUS.CRITICAL
        # empty slot: no status, but link to the nearest stored time
        empty_idx = int(idx_new) - 1
        assert empty_idx != int(idx_old)
        assert slots[empty_idx]["status"] is None
        assert slots[empty_idx]["link_time"] in (t_old, t_new)
        # filled slots link exactly to their stored time
        assert slots[int(idx_new)]["link_time"] == t_new
        # category row: worst status per slot, link only when data exists
        cat_slots = grid[0]["slots"]
        assert cat_slots[int(idx_new)]["status"] == STATUS.CRITICAL
        assert cat_slots[int(idx_new)]["link_time"] == t_new

    def test_placeholder_series_fill_every_slot(self, dummy_status, db):
        series = ut.expand_dummy_status(
            dummy_status(STATUS.INFO),
            timezone.now(),
            settings.PULL_INTERVAL * 4,
            dict(DEFAULT_INSTANCE),
        )
        cat = ut.CategoryNav("C", self._instance("info_i", series))
        grid = ut.build_overview_grid([cat], timezone.now())
        inst_slots = grid[0]["instances"][0]["slots"]
        assert all(s["status"] == STATUS.INFO for s in inst_slots)
        assert all(s["link_time"] == s["time"] for s in inst_slots)
        cat_slots = grid[0]["slots"]
        assert all(s["status"] == STATUS.INFO for s in cat_slots)

    def test_carry_over_fills_window_and_stops_after(self, dummy_status, db):
        step = settings.PULL_INTERVAL
        minutes = int(step.total_seconds() // 60)
        anchor = timezone.now().replace(second=0, microsecond=0)
        anchor = anchor.replace(minute=anchor.minute - anchor.minute % minutes)
        # two stored rows at 3 h and 2 h before the anchor, nothing after:
        # with carry_over=2 h the rows must cover their following slots
        t1 = anchor - datetime.timedelta(hours=3)
        t2 = anchor - datetime.timedelta(hours=2)

        class FakeQS(list):
            pass

        rows = [
            types.SimpleNamespace(time=t1, status=STATUS.OK),
            types.SimpleNamespace(time=t2, status=STATUS.WARNING),
        ]
        inst = self._instance("i", FakeQS(rows))
        inst.carry_over = datetime.timedelta(hours=2)
        cat = ut.CategoryNav("C", inst)
        grid = ut.build_overview_grid([cat], anchor)
        slots = grid[0]["instances"][0]["slots"]

        def idx_of(dt):
            return len(slots) - 1 - int((anchor - dt) / step)

        # before the first row: no data
        assert slots[idx_of(t1) - 1]["status"] is None
        # t1 fills its slot and the carry-over window after it (up to t2)
        assert slots[idx_of(t1)]["status"] == STATUS.OK
        assert slots[idx_of(t1) + 1]["status"] == STATUS.OK
        assert slots[idx_of(t1) + 1]["link_time"] == t1
        # from t2 on the newer row wins
        assert slots[idx_of(t2)]["status"] == STATUS.WARNING
        # the newest slot (anchor) is still covered by t2's carry-over
        assert slots[-1]["status"] == STATUS.WARNING
        assert slots[-1]["link_time"] == t2

    def test_without_carry_over_only_nearest_slots_fill(self, dummy_status, db):
        anchor = timezone.now().replace(second=0, microsecond=0)
        t1 = anchor - datetime.timedelta(hours=3)
        t2 = anchor - datetime.timedelta(hours=2)

        class FakeQS(list):
            pass

        rows = [
            types.SimpleNamespace(time=t1, status=STATUS.OK),
            types.SimpleNamespace(time=t2, status=STATUS.WARNING),
        ]
        inst = self._instance("i", FakeQS(rows))
        # carry_over stays None (default)
        cat = ut.CategoryNav("C", inst)
        grid = ut.build_overview_grid([cat], anchor)
        slots = grid[0]["instances"][0]["slots"]
        filled = [s for s in slots if s["status"] is not None]
        assert len(filled) == 2
        filled_times = {s["link_time"] for s in filled}
        assert filled_times == {t1, t2}

    def test_lattice_mismatch_still_fills_every_row(self, dummy_status, db):
        """Rows map to their nearest slot even when their cadence uses a
        different minute offset from the anchor's lattice."""
        anchor = timezone.now().replace(second=0, microsecond=0)
        # rows every 15 min but offset by 8 minutes from the anchor's lattice
        rows = [
            types.SimpleNamespace(
                time=anchor - datetime.timedelta(minutes=15 * k + 8),
                status=STATUS.OK,
            )
            for k in range(90)
        ]

        class FakeQS(list):
            pass

        inst = self._instance("i", FakeQS(sorted(rows, key=lambda r: r.time)))
        cat = ut.CategoryNav("C", inst)
        grid = ut.build_overview_grid([cat], anchor)
        slots = grid[0]["instances"][0]["slots"]
        filled = [s for s in slots if s["status"] is not None]
        # every row maps to its nearest slot; the interior of the grid is
        # fully covered despite the lattice mismatch
        assert len(filled) >= 88


# ---------------------------------------------------------------------------
# InstanceStatusManager (real DB roundtrip)
# ---------------------------------------------------------------------------


class TestInstanceStatusManager:
    def test_update_or_create_creates_models(self, db):
        InstanceStatus.objects.update_or_create(
            time=timezone.now(),
            instance="example",
            category="Batch System",
            status=STATUS.WARNING,
        )
        assert InstanceStatus.objects.count() == 1
        row = InstanceStatus.objects.get()
        assert row.instance.name == "example"
        assert row.category.name == "Batch System"
        assert row.status == STATUS.WARNING

    def test_update_or_create_updates_existing(self, db):
        t = timezone.now()
        InstanceStatus.objects.update_or_create(
            time=t, instance="example", category="Batch System", status=STATUS.WARNING
        )
        InstanceStatus.objects.update_or_create(
            time=t, instance="example", category="Batch System", status=STATUS.CRITICAL
        )
        assert InstanceStatus.objects.count() == 1
        assert InstanceStatus.objects.get().status == STATUS.CRITICAL

    def test_get_instance_status_within_range(self, db):
        now = timezone.now()
        InstanceStatus.objects.update_or_create(
            time=now, instance="example", category="Batch System", status=STATUS.OK
        )
        result = InstanceStatus.objects.get_instance_status(
            time=now,
            instance_name="example",
            category="Batch System",
            time_range=datetime.timedelta(minutes=15),
        )
        assert result.count() == 1
        assert result.first().status == STATUS.OK

    def test_get_instance_status_missing_returns_dummy_technical_issue(self, db):
        now = timezone.now()
        result = InstanceStatus.objects.get_instance_status(
            time=now,
            instance_name="missing",
            category="Batch System",
            time_range=datetime.timedelta(minutes=15),
        )
        assert isinstance(result, ut.DummyInstanceStatus)
        assert result.status == STATUS.TECHNICAL_ISSUE

    def test_get_instance_status_ignores_too_old(self, db):
        old = timezone.now() - datetime.timedelta(hours=2)
        now = timezone.now()
        InstanceStatus.objects.update_or_create(
            time=old, instance="example", category="Batch System", status=STATUS.OK
        )
        result = InstanceStatus.objects.get_instance_status(
            time=now,
            instance_name="example",
            category="Batch System",
            time_range=datetime.timedelta(minutes=15),
        )
        assert isinstance(result, ut.DummyInstanceStatus)
