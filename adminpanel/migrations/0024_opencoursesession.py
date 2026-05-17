from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):
    dependencies = [
        ("adminpanel", "0023_opencourseregistrationlimit_registration_status"),
    ]

    operations = [
        migrations.CreateModel(
            name="OpenCourseSession",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("day_of_week", models.PositiveSmallIntegerField(default=1)),
                ("period_start", models.PositiveSmallIntegerField(default=1)),
                ("period_end", models.PositiveSmallIntegerField(default=1)),
                ("start_time", models.TimeField(blank=True, null=True)),
                ("end_time", models.TimeField(blank=True, null=True)),
                ("room", models.CharField(blank=True, default="", max_length=120)),
                ("instructor_name", models.CharField(blank=True, default="", max_length=120)),
                ("start_date", models.DateField(blank=True, null=True)),
                ("end_date", models.DateField(blank=True, null=True)),
                ("is_active", models.BooleanField(default=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "section",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="sessions",
                        to="adminpanel.opencoursesection",
                    ),
                ),
            ],
            options={
                "ordering": ["section__class_code", "day_of_week", "period_start", "id"],
            },
        ),
    ]
