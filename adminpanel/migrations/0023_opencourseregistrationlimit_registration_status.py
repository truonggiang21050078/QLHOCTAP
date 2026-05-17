from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0022_subject_is_active"),
    ]

    operations = [
        migrations.AddField(
            model_name="opencourseregistrationlimit",
            name="registration_status",
            field=models.CharField(
                choices=[("open", "OPEN"), ("closed", "CLOSED")],
                default="open",
                max_length=10,
            ),
        ),
    ]

