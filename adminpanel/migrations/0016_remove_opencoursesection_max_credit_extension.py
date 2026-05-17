from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0015_opencoursesection_max_credit_extension"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="opencoursesection",
            name="max_credit_extension",
        ),
    ]
