from django.db import migrations, models
import django.db.models.deletion

class Migration(migrations.Migration):
    dependencies = [("workbench", "0090_test_reevaluation_jobs")]
    operations = [
        migrations.AlterField(model_name="testreevaluationjob", name="test", field=models.ForeignKey(to="workbench.sqltest", related_name="reevaluation_jobs", on_delete=django.db.models.deletion.CASCADE, null=True, blank=True)),
        migrations.AddField(model_name="testreevaluationjob", name="submission", field=models.ForeignKey(to="workbench.submission", related_name="grading_jobs", on_delete=django.db.models.deletion.CASCADE, null=True, blank=True)),
        migrations.AddField(model_name="testreevaluationjob", name="lease_token", field=models.CharField(max_length=40, blank=True, default=""), preserve_default=False),
        migrations.AddField(model_name="testreevaluationjob", name="lease_until", field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="testreevaluationjob", name="completed_units", field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="testreevaluationjob", name="total_units", field=models.PositiveIntegerField(default=0)),
        migrations.AddField(model_name="testreevaluationjob", name="retries", field=models.PositiveSmallIntegerField(default=0)),
    ]
