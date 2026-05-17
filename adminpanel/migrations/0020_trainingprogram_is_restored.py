from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("adminpanel", "0019_generalsetting_tuition_per_credit"),
    ]

    operations = [
        migrations.AddField(
            model_name="trainingprogram",
            name="is_restored",
            field=models.BooleanField(default=False),
        ),
    ]
