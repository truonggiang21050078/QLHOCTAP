from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0016_remove_opencoursesection_max_credit_extension"),
    ]

    operations = [
        migrations.CreateModel(
            name="OpenCourseRegistrationLimit",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("academic_year", models.CharField(default="", max_length=20)),
                ("semester", models.PositiveSmallIntegerField(default=1)),
                ("cohort", models.CharField(default="", max_length=20)),
                ("max_credits", models.PositiveSmallIntegerField(default=25)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
            ],
            options={
                "ordering": ["-academic_year", "-semester", "cohort"],
                "constraints": [
                    models.UniqueConstraint(
                        fields=("academic_year", "semester", "cohort"),
                        name="unique_open_course_registration_limit_term_cohort",
                    )
                ],
            },
        ),
    ]
