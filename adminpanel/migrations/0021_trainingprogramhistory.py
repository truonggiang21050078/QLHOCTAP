from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0020_trainingprogram_is_restored"),
    ]

    operations = [
        migrations.CreateModel(
            name="TrainingProgramHistory",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("program_original_id", models.PositiveIntegerField(default=0)),
                ("program_major", models.CharField(blank=True, default="", max_length=150)),
                ("program_cohort", models.CharField(blank=True, default="", max_length=20)),
                ("program_academic_year", models.CharField(blank=True, default="", max_length=20)),
                ("actor_name", models.CharField(blank=True, default="", max_length=150)),
                ("actor_initial", models.CharField(blank=True, default="A", max_length=2)),
                ("action_key", models.CharField(blank=True, default="updated", max_length=40)),
                ("content", models.TextField(blank=True, default="")),
                (
                    "status_key",
                    models.CharField(
                        choices=[("draft", "Bản nháp"), ("published", "Đã công bố"), ("restored", "Đã khôi phục")],
                        default="draft",
                        max_length=20,
                    ),
                ),
                ("status_label", models.CharField(blank=True, default="Bản nháp", max_length=50)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "program",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=models.deletion.SET_NULL,
                        related_name="history_entries",
                        to="adminpanel.trainingprogram",
                    ),
                ),
            ],
            options={
                "ordering": ["-created_at", "-id"],
            },
        ),
    ]
