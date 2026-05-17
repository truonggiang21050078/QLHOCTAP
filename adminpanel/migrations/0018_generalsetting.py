from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0017_opencourseregistrationlimit"),
    ]

    operations = [
        migrations.CreateModel(
            name="GeneralSetting",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("current_academic_year", models.CharField(default="", max_length=20)),
                ("default_semester", models.PositiveSmallIntegerField(default=1)),
                ("semester1_start_date", models.DateField(blank=True, null=True)),
                ("registration_deadline", models.DateField(blank=True, null=True)),
                ("warning_level_3_gpa", models.DecimalField(decimal_places=1, default=1.0, max_digits=3)),
                ("warning_level_2_gpa", models.DecimalField(decimal_places=1, default=1.5, max_digits=3)),
                ("warning_level_1_gpa", models.DecimalField(decimal_places=1, default=2.0, max_digits=3)),
                ("maintenance_mode", models.BooleanField(default=False)),
                ("session_timeout_minutes", models.PositiveIntegerField(default=60)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["-updated_at"],
            },
        ),
    ]
