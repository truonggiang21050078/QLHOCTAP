from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("webs", "0005_student_major"),
    ]

    operations = [
        migrations.AddField(
            model_name="student",
            name="class_name",
            field=models.CharField(blank=True, default="", max_length=50, null=True),
        ),
    ]
