from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0039_opencourseregistrationlimit_min_credits"),
    ]

    operations = [
        migrations.AddField(
            model_name="subject",
            name="course_type",
            field=models.CharField(
                choices=[("BB", "Bắt buộc"), ("TC", "Tự chọn")],
                default="BB",
                max_length=2,
            ),
        ),
        migrations.AddField(
            model_name="subject",
            name="total_periods",
            field=models.PositiveSmallIntegerField(default=0),
        ),
    ]
