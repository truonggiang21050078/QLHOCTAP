from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0035_opencoursesection_cohort"),
    ]

    operations = [
        migrations.AddField(
            model_name="majorselectionperiod",
            name="class_name",
            field=models.CharField(default="", max_length=20),
        ),
        migrations.RemoveConstraint(
            model_name="majorselectionperiod",
            name="unique_major_selection_period_term",
        ),
        migrations.AddConstraint(
            model_name="majorselectionperiod",
            constraint=models.UniqueConstraint(
                fields=("academic_year", "semester", "class_name"),
                name="unique_major_selection_period_term",
            ),
        ),
    ]
