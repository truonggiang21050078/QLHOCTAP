from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0018_generalsetting"),
    ]

    operations = [
        migrations.AddField(
            model_name="generalsetting",
            name="tuition_per_credit",
            field=models.PositiveIntegerField(default=650000),
        ),
    ]
