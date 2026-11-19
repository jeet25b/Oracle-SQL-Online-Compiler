from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('workbench', '0081_default_result_grading'),
    ]

    operations = [
        migrations.AddField(
            model_name='assignment',
            name='allow_unexecuted_statements',
            field=models.BooleanField(default=True),
        ),
        migrations.AddField(
            model_name='sqltest',
            name='allow_unexecuted_statements',
            field=models.BooleanField(default=True),
        ),
    ]
