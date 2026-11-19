"""Remove generic project data for every task/test deletion path, including bulk deletes."""
from django.db import transaction
from .models import Assignment, SQLTest, ProjectExecution


def cleanup_deleted_delivery(sender, instance, using, **kwargs):
    kind = "daily_task" if sender is Assignment else "test"
    runs = list(ProjectExecution.objects.using(using).select_for_update().select_related("sandbox_connection").filter(
        activity_kind=kind, activity_id=instance.pk))
    if not runs:
        return
    ProjectExecution.objects.using(using).filter(pk__in=[run.pk for run in runs]).update(
        status="cancelled", slot_reserved=False, activity_kind="deleted", activity_id=None,
        source_text="", statements=[], results=[], workspace_state={})
    def finish():
        from .assessment_library import _close_deleted_runs
        _close_deleted_runs(runs)
    transaction.on_commit(finish, using=using)
