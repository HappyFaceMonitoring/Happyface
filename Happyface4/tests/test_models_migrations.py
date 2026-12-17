"""Tests for the Category/Instance unique-name constraints.

The schema must enforce the unique names declared by the models across
concurrent ``get_or_create`` calls. The migration tests also verify that
existing duplicates collapse safely and dependent rows move to the keeper.
"""

import importlib
import threading
import time
from datetime import timedelta

import pytest
from django.db import IntegrityError, OperationalError, connection, transaction
from django.db.models import CharField
from django.utils import timezone
from Happyface4.models import Category, Instance, InstanceStatus

# ---------------------------------------------------------------------------
# Unique constraints (model <-> migration agreement)
# ---------------------------------------------------------------------------


class TestNameUniqueConstraints:
    def test_category_name_is_unique(self, db):
        Category.objects.create(name="unique-category")
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Category.objects.create(name="unique-category")

    def test_instance_name_is_unique(self, db):
        Instance.objects.create(name="unique-instance")
        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Instance.objects.create(name="unique-instance")


# ---------------------------------------------------------------------------
# Parallel update_or_create race (getData instance_parallelization)
# ---------------------------------------------------------------------------


class TestParallelUpdateOrCreate:
    @pytest.mark.django_db(transaction=True)
    def test_parallel_update_or_create_creates_single_category_and_instance(self):
        """N threads race update_or_create with one instance/category name.

        Best effort: the write actually executed is serialized by the storage
        engine (sqlite shared-cache in-memory DB raises "database is locked"
        for concurrent writers, so transient lock errors are retried), but
        the invariant must hold: exactly one Category, one Instance, N
        InstanceStatus rows, and no exceptions from the raced get_or_create
        calls. On a real postgres DB the unique constraint itself resolves
        the race.
        """
        n_threads = 8
        base = timezone.now()
        errors = []
        barrier = threading.Barrier(n_threads)

        def worker(i):
            from django.db import close_old_connections

            try:
                barrier.wait()
                for attempt in range(100):
                    try:
                        InstanceStatus.objects.update_or_create(
                            time=base + timedelta(seconds=i),
                            instance="race_instance",
                            category="race_category",
                            status=0,
                        )
                        break
                    except OperationalError as exc:
                        if "locked" not in str(exc):
                            raise
                        if attempt == 99:  # pragma: no cover - lock storm
                            raise
                        time.sleep(0.05)
            except Exception as exc:  # pragma: no cover - surfaced below
                errors.append(exc)
            finally:
                close_old_connections()

        threads = [threading.Thread(target=worker, args=(i,)) for i in range(n_threads)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        assert errors == []
        assert Category.objects.filter(name="race_category").count() == 1
        assert Instance.objects.filter(name="race_instance").count() == 1
        assert InstanceStatus.objects.count() == n_threads


# ---------------------------------------------------------------------------
# Migration dedupe for existing duplicate rows
# ---------------------------------------------------------------------------


def _drop_unique(model, field_name):
    with connection.schema_editor() as schema_editor:
        old_field = model._meta.get_field(field_name)
        new_field = CharField(max_length=100, verbose_name=old_field.verbose_name)
        new_field.set_attributes_from_name(field_name)
        new_field.model = model
        schema_editor.alter_field(model, old_field, new_field)


def _readd_unique(model, field_name):
    with connection.schema_editor() as schema_editor:
        old_field = model._meta.get_field(field_name)
        new_field = CharField(
            max_length=100, verbose_name=old_field.verbose_name, unique=True
        )
        new_field.set_attributes_from_name(field_name)
        new_field.model = model
        schema_editor.alter_field(model, old_field, new_field)


class TestDedupeMigration:
    @pytest.mark.django_db(transaction=True)
    def test_dedupe_collapses_duplicates_and_repoints(self):
        """Run the 0006 dedupe against deliberately duplicated rows.

        The unique constraint is temporarily dropped (schema editor) so the
        duplicates an old database actually holds can be created, then the
        0006 dedupe callable is invoked directly and must keep the smallest
        pk, repoint the InstanceStatus FKs and delete the duplicates.
        """
        from django.apps import apps as real_apps

        dedupe_module = importlib.import_module(
            "Happyface4.migrations.0006_alter_category_name_alter_instance_name"
        )

        _drop_unique(Category, "name")
        _drop_unique(Instance, "name")
        try:
            cat_keeper = Category.objects.create(name="duplicate-category")
            cat_dup = Category.objects.create(name="duplicate-category")
            # a race can insert more than two rows per name — cover a 3-member
            # group (the dedupe must collapse every member onto the keeper)
            cat_dup2 = Category.objects.create(name="duplicate-category")
            inst_keeper = Instance.objects.create(name="duplicate-instance")
            inst_dup = Instance.objects.create(name="duplicate-instance")
            # distinct names must be left alone
            other_cat = Category.objects.create(name="other-category")
            other_inst = Instance.objects.create(name="other-instance")
            base = timezone.now()
            # status rows pointing at the doomed duplicates (and at the keepers)
            InstanceStatus.objects.create(
                time=base, instance=inst_dup, category=cat_dup, status=0
            )
            InstanceStatus.objects.create(
                time=base + timedelta(minutes=5),
                instance=inst_keeper,
                category=cat_keeper,
                status=1,
            )
            InstanceStatus.objects.create(
                time=base + timedelta(minutes=10),
                instance=other_inst,
                category=other_cat,
                status=2,
            )
            InstanceStatus.objects.create(
                time=base + timedelta(minutes=15),
                instance=inst_keeper,
                category=cat_dup2,
                status=0,
            )

            dedupe_module.dedupe(real_apps, None)

            # duplicates collapsed to the smallest pk, distinct names kept
            assert Category.objects.filter(name="duplicate-category").count() == 1
            assert (
                Category.objects.filter(name="duplicate-category").get().pk
                == cat_keeper.pk
            )
            assert Instance.objects.filter(name="duplicate-instance").count() == 1
            assert (
                Instance.objects.filter(name="duplicate-instance").get().pk
                == inst_keeper.pk
            )
            assert Category.objects.filter(name="other-category").count() == 1
            assert Instance.objects.filter(name="other-instance").count() == 1
            # status rows originally pointing at doomed duplicates repointed
            # to the keepers; the distinct-name row untouched
            statuses = InstanceStatus.objects.all()
            assert statuses.count() == 4
            dup_linked = InstanceStatus.objects.exclude(instance_id=other_inst.pk)
            assert dup_linked.count() == 3
            assert all(s.category_id == cat_keeper.pk for s in dup_linked)
            assert all(s.instance_id == inst_keeper.pk for s in dup_linked)
            assert (
                InstanceStatus.objects.get(instance_id=other_inst.pk).category_id
                == other_cat.pk
            )

            # no-op when there is nothing left to dedupe
            dedupe_module.dedupe(real_apps, None)
            assert Category.objects.filter(name="duplicate-category").count() == 1
        finally:
            _readd_unique(Category, "name")
            _readd_unique(Instance, "name")
