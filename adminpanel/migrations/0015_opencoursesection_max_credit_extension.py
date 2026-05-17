from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0014_remove_student_max_registration_credits"),
    ]

    operations = [
        migrations.AddField(
            model_name="opencoursesection",
            name="max_credit_extension",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
