from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("student", "0006_majororientationpreference_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="majororientationpreference",
            name="review_status",
            field=models.CharField(
                choices=[
                    ("pending", "Chờ duyệt"),
                    ("approved", "Đã duyệt"),
                    ("rejected", "Từ chối"),
                ],
                default="pending",
                max_length=20,
            ),
        ),
    ]

