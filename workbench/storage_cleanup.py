"""Explicit, previewed retention cleanup; never automatic age-based deletion."""
import logging
from datetime import timedelta, datetime
from django import forms
from django.contrib import admin
from django.core import signing
from django.db import transaction, DatabaseError
from django.db.models import Exists, OuterRef, Q, Max
from django.http import HttpResponseForbidden
from django.template.response import TemplateResponse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .models import (Assignment, SQLTest, CompilerQueryHistory, CompilerPasteEvent,
    CompilerClientActivityEvent, CompilerRemoteTerminalCommand, ProjectExecution)

logger = logging.getLogger(__name__)
CATEGORIES = (("history", "SQL execution history"), ("pastes", "Pasted SQL records"),
    ("activity", "Compiler focus/activity events"), ("commands", "Finished remote commands"),
    ("projects", "Completed standalone project executions"),
    ("deleted_assessments", "Leftover execution data for deleted tests and tasks (any age)"))
SALT = "admin.storage-cleanup.v1"


class CleanupForm(forms.Form):
    days = forms.IntegerField(min_value=90, max_value=365, initial=90, label="Keep the most recent (days)",
        widget=forms.NumberInput(attrs={"min":90, "max":365, "step":1}))
    categories = forms.MultipleChoiceField(choices=CATEGORIES, widget=forms.CheckboxSelectMultiple,
        initial=[key for key, _ in CATEGORIES], label="Data to clean")


def cleanup_candidates(key, cutoff):
    if key == "history": return CompilerQueryHistory.objects.filter(executed_at__lt=cutoff)
    if key == "pastes": return CompilerPasteEvent.objects.filter(created_at__lt=cutoff)
    if key == "activity": return CompilerClientActivityEvent.objects.filter(created_at__lt=cutoff)
    if key == "commands":
        return CompilerRemoteTerminalCommand.objects.filter(requested_at__lt=cutoff,
            status__in=["completed", "failed", "expired"]).filter(Q(completed_at__isnull=True) | Q(completed_at__lt=cutoff))
    if key == "deleted_assessments":
        # Generic activity IDs are not foreign keys; older deletions may leave runs.
        # Do not apply retention to data whose parent assessment no longer exists.
        return ProjectExecution.objects.filter(
            status__in=["completed", "cancelled"], slot_reserved=False,
        ).filter(Q(schema_name="") | Q(schema_removed_at__isnull=False)).annotate(
            live_task=Exists(Assignment.objects.filter(pk=OuterRef("activity_id"))),
            live_test=Exists(SQLTest.objects.filter(pk=OuterRef("activity_id"))),
        ).filter(
            Q(activity_kind="deleted")
            | Q(activity_kind="daily_task", live_task=False)
            | Q(activity_kind="test", live_test=False)
        )
    if key == "projects":
        # Assessment leftovers have their own category so previews never count a run twice.
        return ProjectExecution.objects.filter(updated_at__lt=cutoff, status__in=["completed", "cancelled"], slot_reserved=False).filter(
            Q(schema_name="") | Q(schema_removed_at__isnull=False)
        ).exclude(activity_kind__in=["daily_task", "test", "deleted"])
    raise ValueError("Unknown cleanup category")


def preview_cleanup(days, categories, user_id):
    cutoff = timezone.now() - timedelta(days=days)
    rows, limits = [], {}
    for key, label in CATEGORIES:
        if key not in categories: continue
        qs = cleanup_candidates(key, cutoff)
        # UUID commands use an exact count plus fixed cutoff; all others use an ID watermark.
        maximum = qs.aggregate(value=Max("pk"))["value"] if key != "commands" else None
        count = qs.count()
        rows.append(dict(key=key, label=label, count=count))
        limits[key] = dict(maximum=maximum, count=count)
    token = signing.dumps(dict(user=user_id, days=days, categories=categories,
        cutoff=cutoff.isoformat(), limits=limits), salt=SALT)
    return dict(rows=rows, total=sum(row["count"] for row in rows), token=token, cutoff=cutoff)


def apply_cleanup(token, user_id):
    plan = signing.loads(token, salt=SALT, max_age=900)
    if plan["user"] != user_id or not 90 <= int(plan["days"]) <= 365:
        raise ValueError("Preview does not belong to this administrator.")
    cutoff = datetime.fromisoformat(plan["cutoff"])
    if cutoff > timezone.now() - timedelta(days=90):
        raise ValueError("Retention cutoff is invalid.")
    removed = {}
    with transaction.atomic():
        for key in plan["categories"]:
            limit = plan["limits"][key]
            qs = cleanup_candidates(key, cutoff)
            if key != "commands":
                qs = qs.filter(pk__lte=limit["maximum"]) if limit["maximum"] is not None else qs.none()
            if qs.count() != limit["count"]:
                raise ValueError("Eligible records changed. Preview again before deleting.")
            count = 0
            while True:
                ids = list(qs.order_by("pk").values_list("pk", flat=True)[:500])
                if not ids: break
                # Reapply eligibility at deletion time so updated work is not removed.
                deleted, _ = qs.filter(pk__in=ids).delete()
                count += deleted
                if not deleted: break
            removed[key] = count
    logger.info("Storage cleanup by admin %s: retention=%s days, counts=%s", user_id, plan["days"], removed)
    return sum(removed.values())


@require_http_methods(["GET", "POST"])
def storage_cleanup(request):
    if not request.user.is_active or not request.user.is_staff or not request.user.is_superuser:
        return HttpResponseForbidden("Administrator access required.")
    form = CleanupForm(request.POST if request.method == "POST" else None)
    context = {**admin.site.each_context(request), "title":"Storage cleanup", "form":form, "preview":None, "cleanup_error":"", "cleanup_success":""}
    if request.method == "POST":
        try:
            if request.POST.get("action") == "delete":
                if request.POST.get("confirm") != "yes" or request.POST.get("confirmation") != "DELETE":
                    raise ValueError("Tick the confirmation box and type DELETE to continue. Preview again to confirm.")
                total = apply_cleanup(request.POST.get("preview_token", ""), request.user.pk)
                context["cleanup_success"] = f"Cleanup completed. Removed {total} old records. Oracle may retain allocated space for reuse."
                context["form"] = CleanupForm()
            elif form.is_valid():
                context["preview"] = preview_cleanup(form.cleaned_data["days"], form.cleaned_data["categories"], request.user.pk)
        except (signing.BadSignature, ValueError, KeyError, TypeError):
            context["cleanup_error"] = "Cleanup was not performed. Check confirmation and preview again; previews expire after 15 minutes."
        except DatabaseError:
            logger.exception("Storage cleanup database failure")
            context["cleanup_error"] = "Cleanup failed and database changes were rolled back. Check the database and retry."
    return TemplateResponse(request, "admin/storage_cleanup.html", context)
