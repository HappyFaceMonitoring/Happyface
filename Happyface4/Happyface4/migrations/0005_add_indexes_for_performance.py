# Generated migration to add database indexes for performance optimization
# This migration adds critical indexes to the InstanceStatus model to dramatically
# improve query performance when filtering by time, instance, category, and status.

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("Happyface4", "0004_alter_instancestatus_status"),
    ]

    operations = [
        # Add db_index=True to time field
        migrations.AlterField(
            model_name="instancestatus",
            name="time",
            field=models.DateTimeField("Time of the status", db_index=True),
        ),
        # Add db_index=True to category field
        migrations.AlterField(
            model_name="instancestatus",
            name="category",
            field=models.ForeignKey(
                on_delete=models.deletion.CASCADE,
                to="Happyface4.category",
                db_index=True,
            ),
        ),
        # Add db_index=True to instance field
        migrations.AlterField(
            model_name="instancestatus",
            name="instance",
            field=models.ForeignKey(
                on_delete=models.deletion.CASCADE,
                to="Happyface4.instance",
                db_index=True,
            ),
        ),
        # Add db_index=True to status field
        migrations.AlterField(
            model_name="instancestatus",
            name="status",
            field=models.SmallIntegerField(
                choices=[
                    (-2, "technical issue"),
                    (-1, "info"),
                    (0, "ok"),
                    (1, "warning"),
                    (2, "critical"),
                ],
                verbose_name="status of the instance (-2, 'technical issue'),         (-1, 'info'), (0, 'ok'), (1, 'warning'), (2, 'critical')",
                db_index=True,
            ),
        ),
        # Add composite index for common query pattern: instance + category + time
        migrations.AddIndex(
            model_name="instancestatus",
            index=models.Index(
                fields=["instance", "category", "time"],
                name="inststat_inst_cat_time_idx",
            ),
        ),
        # Add composite index for time + status queries
        migrations.AddIndex(
            model_name="instancestatus",
            index=models.Index(
                fields=["time", "status"],
                name="inststat_time_status_idx",
            ),
        ),
        # Add default ordering by time descending
        migrations.AlterModelOptions(
            name="instancestatus",
            options={"ordering": ["-time"]},
        ),
    ]
