from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


class Migration(migrations.Migration):
    dependencies = [("workbench", "0089_test_result_review"), migrations.swappable_dependency(settings.AUTH_USER_MODEL)]
    operations = [migrations.CreateModel(name="TestReevaluationJob", fields=[
        ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
        ("scope", models.CharField(max_length=16)),
        ("status", models.CharField(default="queued", max_length=16)),
        ("snapshot", models.JSONField(default=dict)), ("results", models.JSONField(default=dict)),
        ("error", models.TextField(blank=True)),
        ("created_at", models.DateTimeField(default=django.utils.timezone.now)),
        ("finished_at", models.DateTimeField(null=True, blank=True)),
        ("applied_at", models.DateTimeField(null=True, blank=True)),
        ("test", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reevaluation_jobs", to="workbench.sqltest")),
        ("requested_by", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
    ])]
