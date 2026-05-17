from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0013_student_max_registration_credits"),
    ]

    operations = [
        migrations.RemoveField(
            model_name="student",
            name="max_registration_credits",
        ),
    ]
