from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0028_backfill_student_class_name"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ScheduleSessionHistory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("actor_name", models.CharField(blank=True, default="", max_length=150)),
                ("actor_initial", models.CharField(blank=True, default="A", max_length=2)),
                (
                    "action_key",
                    models.CharField(
                        choices=[("created", "Tạo mới"), ("updated", "Cập nhật"), ("deleted", "Xóa"), ("moved", "Chuyển lớp")],
                        default="updated",
                        max_length=20,
                    ),
                ),
                ("action_label", models.CharField(blank=True, default="Cập nhật", max_length=50)),
                ("section_class_code", models.CharField(blank=True, default="", max_length=40)),
                ("subject_name", models.CharField(blank=True, default="", max_length=255)),
                ("changes", models.JSONField(blank=True, default=list)),
                ("note", models.CharField(blank=True, default="", max_length=255)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "actor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="schedule_session_history_entries",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "section",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="session_history_entries",
                        to="adminpanel.opencoursesection",
                    ),
                ),
                (
                    "session",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="history_entries",
                        to="adminpanel.opencoursesession",
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at", "-id"],
            },
        ),
    ]
