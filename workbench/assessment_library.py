"""Assessment library and separately scheduled class/lab deliveries."""
from urllib.parse import urlencode
from decimal import Decimal

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import DatabaseError, transaction
from django.db.models import Exists, OuterRef, Q
from django.http import HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from django.views.decorators.http import require_POST, require_http_methods

from .daily_task_workflow import ScheduleForm
from .models import (AssessmentDefinition, Assignment, ClassSection, CompilerLab,
                     PortalUser, SQLTest, SQLTestQuestion, TeacherAssignment)


def teaching_classes(user):
    ids = TeacherAssignment.objects.filter(teacher=user).values("class_section_id")
    return ClassSection.objects.filter(pk__in=ids, is_active=True, course__is_active=True).select_related("course").order_by("course__name", "name", "section", "group")


class LabSelect(forms.Select):
    def create_option(self, name, value, label, selected, index, subindex=None, attrs=None):
        option = super().create_option(name, value, label, selected, index, subindex, attrs)
        if value and hasattr(value, "instance"):
            option["attrs"]["data-class"] = value.instance.class_section_id
        return option


class MappingForm(ScheduleForm):
    paste_policy_present = forms.CharField(required=False, initial="1", widget=forms.HiddenInput())
    restrict_paste = forms.BooleanField(required=False, initial=True, label="Restrict paste in student assessment")

    def clean_restrict_paste(self):
        if "restrict_paste" not in self.data and self.data.get("paste_policy_present")!="1": return True
        return self.cleaned_data["restrict_paste"]

    class_sections = forms.ModelMultipleChoiceField(queryset=ClassSection.objects.none(), label="Classes", widget=forms.SelectMultiple(attrs={"size": 5}))
    lab = forms.ModelChoiceField(queryset=CompilerLab.objects.none(), required=False, label="Lab (optional)", empty_label="Whole selected classes", widget=LabSelect)
    published = forms.BooleanField(required=False, label="Publish this mapping for students")
    frequency = forms.ChoiceField(choices=SQLTest.ScheduleFrequency.choices, initial="anytime", label="Availability")
    opens = forms.TimeField(required=False, label="Daily opening time", widget=forms.TimeInput(attrs={"type": "time"}))
    closes = forms.TimeField(required=False, label="Daily closing time", widget=forms.TimeInput(attrs={"type": "time"}))
    weekdays = forms.MultipleChoiceField(required=False, choices=list(enumerate(["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"])), widget=forms.CheckboxSelectMultiple)
    allow_unexecuted_statements = forms.BooleanField(required=False, initial=True, label="Allow students to save/submit unexecuted statements")
    field_order = ("class_sections", "lab", "start_at", "due_at", "late_until", "late_policy", "duration_minutes", "frequency", "opens", "closes", "weekdays", "allow_unexecuted_statements", "restrict_paste", "paste_policy_present", "published")

    def __init__(self, *args, user, kind, **kwargs):
        super().__init__(*args, **kwargs)
        self.kind = kind
        self.user = user
        self.fields["class_sections"].queryset = teaching_classes(user)
        self.fields["lab"].queryset = CompilerLab.objects.filter(class_section__in=teaching_classes(user), is_active=True).select_related("class_section__course").order_by("class_section__name", "name")
        self.fields["lab"].help_text = "Choose one class and one of its labs, or leave blank for whole classes."
        if kind == "daily":
            for field in ("frequency", "opens", "closes", "weekdays"):
                self.fields.pop(field)
        else:
            self.fields.pop("late_policy")
            self.fields["frequency"].help_text = "Lab time follows the selected lab’s active laboratory timetable, including its dates and recurring days. Manual opening and closing times are ignored."
            self.fields["due_at"].label = "Close submissions at (optional)"

    def clean(self):
        data = super().clean()
        classes = list(data.get("class_sections", []))
        lab = data.get("lab")
        if lab and (len(classes) != 1 or classes[0].pk != lab.class_section_id):
            self.add_error("lab", "Choose exactly one class and a lab belonging to it.")
        if self.kind == "test" and data.get("frequency") == "lab_time":
            if not lab:
                self.add_error("lab", "Choose a lab to use its timetable for test availability.")
            elif not lab_time_entries(self.user.pk, lab.class_section_id, lab.pk).exists():
                self.add_error("lab", "Add an active laboratory timetable for this lab and teacher before choosing Lab time.")
            data["opens"] = None
            data["closes"] = None
            data["weekdays"] = []
        elif self.kind == "test" and data.get("frequency") not in (None, "anytime"):
            if not data.get("opens") or not data.get("closes") or data["opens"] == data["closes"]:
                self.add_error("opens", "Set different opening and closing times for scheduled tests.")
            if data.get("frequency") == "weekly" and not data.get("weekdays"):
                self.add_error("weekdays", "Choose at least one weekday.")
        return data


def lab_time_entries(teacher_id, class_section_id, lab_id):
    from .models import TimetableEntry
    return TimetableEntry.objects.filter(
        allocation__teacher_id=teacher_id, allocation__class_section_id=class_section_id,
        allocation__teaching_type=TeacherAssignment.TeachingType.LABORATORY,
        is_active=True,
    ).filter(Q(allocation__lab_id=lab_id) | Q(allocation__lab__isnull=True))


def library_context(request, kind):
    model = Assignment if kind == "daily" else SQLTest
    owned = AssessmentDefinition.objects.filter(created_by=request.user, kind=kind, parent_task__isnull=True)
    linked = model.objects.filter(assessment_id=OuterRef("pk"))
    owned = owned.annotate(has_mappings=Exists(linked), has_published=Exists(linked.filter(published=True)))
    stats = {"total": owned.count(), "drafts": owned.filter(has_mappings=False).count(), "published": owned.filter(has_published=True).count()}
    query = request.GET.get("q", "").strip()[:200]
    status = request.GET.get("status", "")
    if query:
        owned = owned.filter(Q(code__icontains=query) | Q(title__icontains=query))
    if status == "draft":
        owned = owned.filter(has_mappings=False)
    elif status == "published":
        owned = owned.filter(has_published=True)
    elif status == "mapped":
        owned = owned.filter(has_mappings=True, has_published=False)
    page = Paginator(owned.order_by("-created_at", "-pk"), 12).get_page(request.GET.get("page"))
    records = list(page.object_list)
    ids = [entry.pk for entry in records]
    deliveries = model.objects.filter(assessment_id__in=ids).select_related("class_section__course", "lab").order_by("pk")
    groups = {}
    for delivery in deliveries:
        key = (delivery.assessment_id, delivery.class_section_id, delivery.lab_id) if kind == "daily" else (delivery.pk,)
        if key not in groups:
            delivery.question_count = 0
            groups[key] = delivery
        parent = groups[key]
        parent.question_count += 1
        parent.published = parent.published or delivery.published
    by_assessment = {}
    for delivery in groups.values():
        by_assessment.setdefault(delivery.assessment_id, []).append(delivery)
    for entry in records:
        entry.deliveries = by_assessment.get(entry.pk, [])
        questions = entry.payload.get("questions") or [entry.payload]
        entry.question_count = len(questions)
        entry.total_marks = sum((Decimal(str(question.get("marks", question.get("max_score", 1)) or 1)) for question in questions), Decimal("0"))
        entry.mapping_form = MappingForm(user=request.user, kind=kind, auto_id=f"map-{entry.pk}-%s", initial={
            "allow_unexecuted_statements": entry.payload.get("allow_unexecuted_statements", True),
            "restrict_paste": entry.payload.get("restrict_paste", True),
            "duration_minutes": entry.payload.get("duration_minutes", 60 if kind == "test" else None),
        })
        entry.preview_questions = [{**question, "prompt": question.get("prompt") or question.get("instructions", ""), "marks": question.get("marks", question.get("max_score", 1))} for question in questions]
    return {"library_entries": records, "library_page": page, "library_stats": stats,
            "library_kind": kind, "library_q": query, "library_status": status,
            "library_query": urlencode({"view": "library", "q": query, "status": status}),
            "library_path": "/portal/daily-tasks/" if kind == "daily" else "/portal/tests/",
            "library_notice": request.session.pop("assessment_deleted_notice", ""),
            "mapping_notice": request.session.pop("assessment_mapping_notice", "")}


def create_mappings(entry, data, user):
    """Lock the content parent so concurrent requests cannot duplicate a mapping."""
    model = Assignment if entry.kind == "daily" else SQLTest
    with transaction.atomic():
        entry = AssessmentDefinition.objects.select_for_update().get(pk=entry.pk, created_by=user)
        classes = list(data["class_sections"])
        lab = data.get("lab")
        # Recheck authorization and active records after obtaining the lock.
        permitted = set(teaching_classes(user).values_list("pk", flat=True))
        if any(section.pk not in permitted for section in classes):
            raise ValueError("Class access changed. Choose active assigned classes again.")
        if lab and not CompilerLab.objects.filter(pk=lab.pk, is_active=True, class_section_id=classes[0].pk).exists():
            raise ValueError("This lab is no longer available.")
        existing = model.objects.filter(assessment=entry, class_section__in=classes, lab=lab)
        if existing.exists():
            raise ValueError("A selected class/lab is already mapped. Manage its existing mapping below.")
        for section in classes:
            common = dict(assessment=entry, class_section=section, lab=lab, created_by=user, title=entry.title, published=data.get("published", False), allow_unexecuted_statements=data.get("allow_unexecuted_statements", True), restrict_paste=data.get("restrict_paste", True))
            payload = entry.payload
            if entry.kind == "daily":
                questions = payload.get("questions") or [payload]
                for index, question in enumerate(questions, 1):
                    content = {**payload, **question}
                    fields = {key: content[key] for key in ("instructions", "general_instructions", "starter_sql", "tags", "hint", "sample_schema", "max_score", "grading_mode", "expected_sql", "verification_sql") if key in content}
                    fields["max_score"] = content.get("marks", content.get("max_score", 1))
                    title = entry.title if len(questions) == 1 else f"{entry.title[:180]} · Q{index}"
                    model.objects.create(**{**common, "title": title}, **fields, duration_minutes=data.get("duration_minutes"), start_at=data.get("start_at"), due_at=data.get("due_at"), late_until=data.get("late_until"), late_policy=data.get("late_policy", "allow"), enabled_at=timezone.now() if common["published"] else None)
            else:
                fields = {key: payload[key] for key in ("instructions", "sample_schema", "total_marks", "grading_mode", "allow_typed_answer", "email_results_on_submit") if key in payload}
                fields["duration_minutes"] = data.get("duration_minutes") or payload.get("duration_minutes", 60)
                test = model.objects.create(**common, **fields, course=section.course, starts_at=data.get("start_at"), ends_at=data.get("due_at"), late_until=data.get("late_until"), schedule_frequency=data.get("frequency", "anytime"), schedule_start_time=data.get("opens"), schedule_end_time=data.get("closes"), schedule_weekdays=[int(day) for day in data.get("weekdays", [])] if data.get("frequency") == "weekly" else [])
                SQLTestQuestion.objects.bulk_create([SQLTestQuestion(test=test, position=index, prompt=question["prompt"], expected_sql=question.get("expected_sql", ""), verification_sql=question.get("verification_sql", ""), marks=question.get("marks", 1)) for index, question in enumerate(payload["questions"], 1)])


@login_required(login_url="/portal/")
@require_POST
def manage_mapping(request, assessment_id):
    from .portal_views import (_active_portal_role, _render_dashboard, _available_portal_roles,
                               _global_default_accent, _dashboard_path, _dashboard_navigation_items)
    if _active_portal_role(request) != PortalUser.Role.TEACHER:
        return HttpResponseForbidden("Teacher access required.")
    entry = get_object_or_404(AssessmentDefinition, pk=assessment_id, created_by=request.user, parent_task__isnull=True)
    path = "/portal/daily-tasks/" if entry.kind == "daily" else "/portal/tests/"
    form = MappingForm(request.POST, user=request.user, kind=entry.kind)
    error = ""
    if request.POST.get("action") in {"publish", "pause"}:
        model = Assignment if entry.kind == "daily" else SQLTest
        with transaction.atomic():
            mapping = get_object_or_404(model.objects.select_for_update(), pk=request.POST.get("mapping_id") if request.POST.get("mapping_id", "").isdigit() else None, assessment=entry, created_by=request.user)
            if not teaching_classes(request.user).filter(pk=mapping.class_section_id).exists() or (mapping.lab_id and not mapping.lab.is_active):
                error = "This class or lab is inactive or no longer assigned to you."
            else:
                mapping.published = request.POST["action"] == "publish"
                fields = ["published"]
                if entry.kind == "daily" and mapping.published and not mapping.enabled_at:
                    mapping.enabled_at = timezone.now()
                    fields.append("enabled_at")
                if entry.kind == "daily":
                    members = Assignment.objects.filter(assessment=entry, class_section_id=mapping.class_section_id, lab_id=mapping.lab_id, created_by=request.user)
                    if mapping.published:
                        members.filter(Q(published=False) | Q(enabled_at__isnull=True)).update(enabled_at=timezone.now())
                    members.update(published=mapping.published)
                else:
                    mapping.save(update_fields=fields)
        if not error:
            request.session["assessment_mapping_notice"] = ("Mapping published successfully for eligible enrolled students."
                if request.POST["action"] == "publish" else "Mapping paused successfully. It is hidden from students.")
            return redirect(path + "?view=library#portal-action-message")
    elif form.is_valid():
        try:
            create_mappings(entry, form.cleaned_data, request.user)
        except ValueError as exc:
            error = str(exc)
        except DatabaseError as exc:
            if "ORA-01536" not in str(exc):
                raise
            error = ("The mapping could not be saved because the portal database storage quota is full. "
                     "Ask your portal administrator to increase the database account's tablespace quota, "
                     "then retry. Your selected values are still shown below. No new mappings were saved.")
        else:
            visibility = ("Published for eligible enrolled students. Test start times and availability still apply."
                          if form.cleaned_data.get("published") else
                          "Saved as a draft. Publish this mapping in the library to make it visible to students.")
            request.session["assessment_mapping_notice"] = f"Class mapping saved successfully. {visibility}"
            return redirect(path + "?view=library#portal-action-message")
    if not error and form.errors:
        error = "The mapping was not saved. Please correct the highlighted fields below."
    context = {"user": request.user, "portal_role": "TEACHER", "entry": entry, "mapping_form": form, "mapping_error": error,
               "library_path": path, "is_daily_tasks_page": entry.kind == "daily", "is_tests_page": entry.kind == "test",
               "has_multiple_roles": len(_available_portal_roles(request.user)) > 1, "global_default_accent": _global_default_accent(),
               "dashboard_home_path": _dashboard_path("TEACHER"), "dashboard_navigation_items": _dashboard_navigation_items("TEACHER")}
    return _render_dashboard("assessment-mapping.html", context, request)



def _deletion_counts(entry):
    from .models import Submission, TestAttempt, ProjectExecution
    ids = [entry.pk, *entry.question_drafts.values_list("pk", flat=True)]
    daily = Assignment.objects.filter(assessment_id__in=ids)
    tests = SQLTest.objects.filter(assessment_id__in=ids)
    mappings = len(set(daily.values_list("class_section_id", "lab_id"))) if entry.kind == "daily" else tests.count()
    runs = ProjectExecution.objects.filter(
        Q(activity_kind="daily_task", activity_id__in=daily.values("pk")) |
        Q(activity_kind="test", activity_id__in=tests.values("pk"))
    )
    return {"questions": len(entry.payload.get("questions") or [entry.payload]),
            "mappings": mappings, "daily_submissions": Submission.objects.filter(assignment__in=daily).count(),
            "test_attempts": TestAttempt.objects.filter(test__in=tests).count(),
            "active_sandboxes": runs.exclude(status__in=["completed", "cancelled"]).count()}


def _close_deleted_runs(runs):
    import logging
    from .project_sqlplus import close_project_session
    from .project_schemas import remove_schema
    for run in runs:
        try:
            close_project_session(run.pk)
        except Exception:
            logging.getLogger(__name__).exception("Could not close deleted assessment run %s", run.pk)
            continue
        try:
            removed = remove_schema(run)
            if removed is not False and (not run.schema_name or run.schema_removed_at):
                from .models import ProjectExecution
                ProjectExecution.objects.filter(pk=run.pk, status="cancelled", activity_kind="deleted").delete()
        except Exception:
            # Keep only the scrubbed lease until sandbox cleanup can be retried.
            logging.getLogger(__name__).exception("Cleanup pending for deleted assessment run %s", run.pk)


@login_required(login_url="/portal/")
@require_http_methods(["GET", "POST"])
def delete_assessment(request, assessment_id):
    from django.db.models.deletion import ProtectedError
    from .models import AuditEvent, ProjectExecution
    from .portal_views import (_active_portal_role, _render_dashboard, _available_portal_roles,
                               _global_default_accent, _dashboard_path, _dashboard_navigation_items)
    if _active_portal_role(request) != PortalUser.Role.TEACHER:
        return HttpResponseForbidden("Teacher access required.")
    entry = get_object_or_404(AssessmentDefinition, pk=assessment_id, created_by=request.user, parent_task__isnull=True)
    path = "/portal/daily-tasks/" if entry.kind == "daily" else "/portal/tests/"
    error = ""
    status = 200
    if request.method == "POST":
        if request.POST.get("confirm_delete") != "yes":
            error = "Confirm that you want to permanently delete this entire task or test."
            status = 400
        else:
            try:
                with transaction.atomic():
                    entry = get_object_or_404(AssessmentDefinition.objects.select_for_update(), pk=entry.pk, created_by=request.user, parent_task__isnull=True)
                    aliases = list(entry.question_drafts.select_for_update())
                    if any(alias.created_by_id != request.user.pk for alias in aliases):
                        return HttpResponseForbidden("Linked content belongs to another author.")
                    ids = [entry.pk, *[alias.pk for alias in aliases]]
                    daily = Assignment.objects.filter(assessment_id__in=ids)
                    tests = SQLTest.objects.filter(assessment_id__in=ids)
                    # Serialize deletion against submissions before removing their deliveries.
                    list(daily.select_for_update().values_list("pk", flat=True))
                    list(tests.select_for_update().values_list("pk", flat=True))
                    counts = _deletion_counts(entry)
                    code = entry.code
                    AuditEvent.objects.create(actor=request.user, action="assessment_deleted", target=code,
                        details={"kind": entry.kind, "title": entry.title, **counts, "retired_codes": [code]+[alias.code for alias in aliases]})
                    daily.delete()
                    tests.delete()
                    if aliases:
                        AssessmentDefinition.objects.filter(pk__in=[alias.pk for alias in aliases]).delete()
                    entry.delete()
                request.session["assessment_deleted_notice"] = code
                return redirect(path + "?view=library")
            except ProtectedError:
                error = "This assessment still has protected linked content. Nothing was deleted."
                status = 409
    context = {"user": request.user, "portal_role": "TEACHER", "entry": entry,
        "delete_counts": _deletion_counts(entry), "delete_error": error, "library_path": path,
        "is_daily_tasks_page": entry.kind == "daily", "is_tests_page": entry.kind == "test",
        "has_multiple_roles": len(_available_portal_roles(request.user)) > 1,
        "global_default_accent": _global_default_accent(), "dashboard_home_path": _dashboard_path("TEACHER"),
        "dashboard_navigation_items": _dashboard_navigation_items("TEACHER")}
    response = _render_dashboard("assessment-delete.html", context, request)
    response.status_code = status
    return response
