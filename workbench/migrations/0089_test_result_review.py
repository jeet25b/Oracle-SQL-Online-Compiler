from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("workbench", "0088_sqltest_lab_time")]
    operations = [
        migrations.AddField(model_name="testattempt", name="result_published_at", field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="testanswer", name="objection", field=models.TextField(blank=True, default=""), preserve_default=False),
        migrations.AddField(model_name="testanswer", name="objection_at", field=models.DateTimeField(null=True, blank=True)),
        migrations.AddField(model_name="testanswer", name="objection_reply", field=models.TextField(blank=True, default=""), preserve_default=False),
        migrations.AddField(model_name="testanswer", name="objection_reviewed_at", field=models.DateTimeField(null=True, blank=True)),
    ]
