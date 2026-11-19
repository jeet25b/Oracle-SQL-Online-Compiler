from django.apps import AppConfig
from django.db.models.deletion import ProtectedError


def protect_superuser_deletion(sender, instance, **kwargs):
    if instance.is_superuser:
        raise ProtectedError("Superuser accounts cannot be deleted.", [instance])

class WorkbenchConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "workbench"
    verbose_name = "Oracle SQL Workbench"

    def ready(self):
        from django.db.models.signals import pre_delete
        from .models import PortalUser, Assignment, SQLTest
        from .deletion_cleanup import cleanup_deleted_delivery
        for model in (Assignment, SQLTest):
            pre_delete.connect(cleanup_deleted_delivery, sender=model, dispatch_uid=f"workbench.cleanup_deleted_delivery.{model.__name__}")
        pre_delete.connect(protect_superuser_deletion, sender=PortalUser, dispatch_uid="workbench.protect_superuser_deletion")
        from .user_change_log import connect_signals
        connect_signals()
