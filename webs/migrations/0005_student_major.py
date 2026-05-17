from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("webs", "0004_student_user"),
    ]

    operations = [
        migrations.AddField(
            model_name="student",
            name="major",
            field=models.CharField(blank=True, default="", max_length=150, null=True),
        ),
    ]
