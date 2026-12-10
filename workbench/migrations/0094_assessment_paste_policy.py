from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("workbench", "0093_assessment_guard")]
    operations = [
        migrations.AddField(model_name="assignment", name="restrict_paste", field=models.BooleanField(default=True, db_default=True, help_text="Restrict student paste and drag/drop during this assessment.")),
        migrations.AddField(model_name="sqltest", name="restrict_paste", field=models.BooleanField(default=True, db_default=True, help_text="Restrict student paste and drag/drop during this assessment.")),
    ]
