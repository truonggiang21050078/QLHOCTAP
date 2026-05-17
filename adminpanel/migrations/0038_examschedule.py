from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0037_scorerecord_publish_tracking"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="ExamSchedule",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("class_name", models.CharField(default="", max_length=50)),
                ("academic_year", models.CharField(default="", max_length=20)),
                ("semester", models.PositiveSmallIntegerField(default=1)),
                ("exam_date", models.DateField()),
                ("exam_shift", models.CharField(default="", max_length=50)),
                ("exam_room", models.CharField(default="", max_length=120)),
                (
                    "exam_type",
                    models.CharField(
                        choices=[("essay", "Tự luận"), ("multiple_choice", "Trắc nghiệm")],
                        default="essay",
                        max_length=20,
                    ),
                ),
                ("is_published", models.BooleanField(default=False)),
                ("published_at", models.DateTimeField(blank=True, null=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "published_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="published_exam_schedules",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "subject",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="exam_schedules",
                        to="adminpanel.subject",
                    ),
                ),
            ],
            options={
                "ordering": ["exam_date", "exam_shift", "class_name", "subject__subject_code", "-updated_at"],
            },
        ),
        migrations.AddConstraint(
            model_name="examschedule",
            constraint=models.UniqueConstraint(
                fields=("class_name", "subject", "academic_year", "semester", "exam_date", "exam_shift"),
                name="unique_exam_schedule_class_subject_term_shift",
            ),
        ),
    ]
