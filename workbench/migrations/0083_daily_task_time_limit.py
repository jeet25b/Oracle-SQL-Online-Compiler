from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ('workbench', '0082_allow_unexecuted_statements'),
    ]

    operations = [
        migrations.AddField(
            model_name='assignment',
            name='duration_minutes',
            field=models.PositiveIntegerField(blank=True, help_text='Optional per-student time limit.', null=True),
        ),
        migrations.AddField(
            model_name='dailytaskanswerdraft',
            name='started_at',
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
