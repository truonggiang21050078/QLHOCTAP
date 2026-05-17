from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0033_majorselectionperiod_majorselectionquota_and_more"),
    ]

    operations = [
        migrations.CreateModel(
            name="MajorSelectionPublishedMajorSnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("previous_major", models.CharField(blank=True, default="", max_length=150)),
                ("published_major", models.CharField(blank=True, default="", max_length=150)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("period", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="published_major_snapshots", to="adminpanel.majorselectionperiod")),
                ("student", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="major_selection_published_snapshots", to="adminpanel.student")),
            ],
            options={
                "ordering": ["period_id", "student_id"],
            },
        ),
        migrations.AddConstraint(
            model_name="majorselectionpublishedmajorsnapshot",
            constraint=models.UniqueConstraint(fields=("period", "student"), name="unique_major_selection_published_snapshot_period_student"),
        ),
    ]

