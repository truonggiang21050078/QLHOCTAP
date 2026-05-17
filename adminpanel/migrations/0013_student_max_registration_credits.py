from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0012_academicyearcatalog"),
    ]

    operations = [
        migrations.AddField(
            model_name="student",
            name="max_registration_credits",
            field=models.PositiveSmallIntegerField(default=25),
        ),
    ]
