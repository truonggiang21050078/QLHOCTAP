from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0038_examschedule"),
    ]

    operations = [
        migrations.AddField(
            model_name="opencourseregistrationlimit",
            name="min_credits",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]

