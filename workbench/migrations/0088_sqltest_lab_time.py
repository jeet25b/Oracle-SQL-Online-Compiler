from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("workbench", "0087_project_lab_file_shared_classes")]
    operations = [migrations.AlterField(
        model_name="sqltest", name="schedule_frequency",
        field=models.CharField(max_length=8, default="anytime", choices=[("anytime", "Anytime"), ("daily", "Daily"), ("weekly", "Weekly"), ("lab_time", "Lab time")]),
    )]
