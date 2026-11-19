from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('workbench', '0080_dailytask_answer_draft'),
    ]

    operations = [
        migrations.AlterField(
            model_name='assignment',
            name='grading_mode',
            field=models.CharField(
                choices=[('manual', 'Teacher review'), ('sql_match', 'Match SQL statement'), ('result_match', 'Compare execution results (all SQL)')],
                default='result_match',
                max_length=16,
            ),
        ),
        migrations.AlterField(
            model_name='sqltest',
            name='grading_mode',
            field=models.CharField(
                choices=[('manual', 'Teacher review'), ('sql_match', 'Match SQL statement'), ('result_match', 'Compare execution results (all SQL)')],
                default='result_match',
                max_length=16,
            ),
        ),
    ]
