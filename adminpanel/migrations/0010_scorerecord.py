from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0009_opencoursesection"),
    ]

    operations = [
        migrations.CreateModel(
            name="ScoreRecord",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("process_score", models.DecimalField(blank=True, decimal_places=2, max_digits=4, null=True)),
                ("final_exam_score", models.DecimalField(blank=True, decimal_places=2, max_digits=4, null=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "section",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="score_records",
                        to="adminpanel.opencoursesection",
                    ),
                ),
                (
                    "student",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="score_records",
                        to="adminpanel.student",
                    ),
                ),
            ],
            options={
                "ordering": ["student__student_code"],
            },
        ),
        migrations.AddConstraint(
            model_name="scorerecord",
            constraint=models.UniqueConstraint(
                fields=("student", "section"),
                name="unique_score_record_student_section",
            ),
        ),
    ]
