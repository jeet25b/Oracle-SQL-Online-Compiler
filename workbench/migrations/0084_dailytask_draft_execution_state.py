from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("workbench", "0083_daily_task_time_limit"),
    ]

    operations = [
        migrations.AddField(
            model_name="dailytaskanswerdraft",
            name="is_executed",
            field=models.BooleanField(
                default=True,
                help_text="Whether this answer was successfully executed in the assessment sandbox.",
            ),
        ),
    ]
