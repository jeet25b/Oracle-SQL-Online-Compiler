import csv
import json
import os
from datetime import date, datetime, time, timedelta
from decimal import Decimal, InvalidOperation

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, HttpResponse, HttpResponseForbidden, HttpResponseNotFound, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .assessment_library import teaching_classes
from .models import (
    Assignment, ClassSection, ClassworkComment, ClassworkItem, ClassworkSubmission,
    Enrollment, FeedbackMacro, PortalNotification, PortalUser, SQLTest, Submission,
    TestAttempt,
)


UPLOAD_EXTENSIONS = ("pdf", "doc", "docx", "ppt", "pptx", "xls", "xlsx", "csv", "txt", "md", "sql", "zip", "png", "jpg", "jpeg")
MAX_UPLOAD_SIZE = 25 * 1024 * 1024


class ClassworkForm(forms.ModelForm):
    quiz_questions = forms.CharField(required=False, widget=forms.HiddenInput())

    class Meta:
        model = ClassworkItem
        fields = ("kind", "class_section", "title", "topic", "instructions", "attachment", "max_score", "opens_at", "due_at")
        widgets = {
            "title": forms.TextInput(attrs={"maxlength": 200}),
            "topic": forms.TextInput(attrs={"maxlength": 120, "placeholder": "e.g. Unit 1 · SQL basics"}),
            "instructions": forms.Textarea(attrs={"rows": 4}),
            "attachment": forms.ClearableFileInput(attrs={"accept": ".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.csv,.txt,.md,.sql,.zip,.png,.jpg,.jpeg"}),
            "opens_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "due_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, teacher, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["class_section"].queryset = teaching_classes(teacher)
        self.fields["class_section"].label = "Class"
        self.fields["attachment"].required = False
        self.fields["attachment"].validators = [FileExtensionValidator(UPLOAD_EXTENSIONS)]
        self.fields["max_score"].required = False

    def clean_attachment(self):
        upload = self.cleaned_data.get("attachment")
        if upload and upload.size > MAX_UPLOAD_SIZE:
            raise ValidationError("Attachments must be 25 MB or smaller.")
        return upload

    def clean(self):
        cleaned = super().clean()
        kind = cleaned.get("kind")
        if cleaned.get("opens_at") and cleaned.get("due_at") and cleaned["opens_at"] > cleaned["due_at"]:
            self.add_error("due_at", "Due date must be after the opening date.")
        if kind == ClassworkItem.Kind.QUIZ:
            try:
                questions = json.loads(cleaned.get("quiz_questions") or "[]")
            except (ValueError, TypeError):
                questions = None
            if not isinstance(questions, list) or not questions:
                self.add_error("quiz_questions", "Add at least one quiz question.")
                return cleaned
            normalized = []
            for index, question in enumerate(questions, 1):
                if not isinstance(question, dict):
                    self.add_error("quiz_questions", f"Question {index} is invalid.")
                    continue
                prompt = str(question.get("prompt", "")).strip()[:3000]
                kind_value = question.get("type", "multiple_choice")
                try:
                    points = Decimal(str(question.get("points", "1")))
                except (InvalidOperation, TypeError):
                    points = Decimal("1")
                if not prompt or kind_value not in {"multiple_choice", "short_answer"} or points <= 0:
                    self.add_error("quiz_questions", f"Question {index} needs prompt, a supported type, and positive points.")
                    continue
                item = {"prompt": prompt, "type": kind_value, "points": str(points)}
                if kind_value == "multiple_choice":
                    options = [str(value).strip()[:500] for value in question.get("options", []) if str(value).strip()]
                    correct = str(question.get("correct", ""))
                    if len(options) < 2 or correct not in options:
                        self.add_error("quiz_questions", f"Question {index} needs at least two choices and one correct choice.")
                        continue
                    item.update({"options": options, "correct": correct})
                normalized.append(item)
            cleaned["questions"] = normalized
            if normalized:
                cleaned["max_score"] = sum((Decimal(question["points"]) for question in normalized), Decimal("0"))
        else:
            cleaned["max_score"] = Decimal("0") if kind == ClassworkItem.Kind.MATERIAL else (cleaned.get("max_score") or Decimal("100"))
        return cleaned


def _role(request):
    from .portal_views import _active_portal_role
    return _active_portal_role(request) or request.user.role


def _dashboard_context(request, role, **extra):
    from .portal_views import _available_portal_roles, _dashboard_navigation_items, _dashboard_path, _global_default_accent
    return {
        "user": request.user, "portal_role": role,
        "profile_role": request.user.get_role_display(),
        "has_multiple_roles": len(_available_portal_roles(request.user)) > 1,
        "global_default_accent": _global_default_accent(),
        "dashboard_navigation_items": _dashboard_navigation_items(role),
        "dashboard_home_path": _dashboard_path(role), "is_classwork_page": True,
        **extra,
    }


def _notify(recipient, actor, kind, title, message="", target_url=""):
    if recipient and recipient.pk != getattr(actor, "pk", None):
        PortalNotification.objects.create(recipient=recipient, actor=actor, kind=kind, title=title[:180], message=message[:500], target_url=target_url[:500])


def _can_access_item(user, role, item):
    if role == PortalUser.Role.TEACHER:
        return item.created_by_id == user.pk and teaching_classes(user).filter(pk=item.class_section_id).exists()
    return role == PortalUser.Role.STUDENT and Enrollment.objects.filter(student=user, class_section_id=item.class_section_id, active=True).exists()


def _public_questions(questions):
    return [{key: value for key, value in question.items() if key != "correct"} for question in questions]


@login_required(login_url="/portal/")
@require_http_methods(["GET", "POST"])
def classwork_hub(request):
    role = _role(request)
    if role not in {PortalUser.Role.TEACHER, PortalUser.Role.STUDENT}:
        return redirect("/portal/choose-role/")
    message = ""
    form = None
    if role == PortalUser.Role.TEACHER:
        if request.method == "POST":
            action = request.POST.get("action", "create")
            if action == "create":
                form = ClassworkForm(request.POST, request.FILES, teacher=request.user)
                if form.is_valid():
                    item = form.save(commit=False)
                    item.created_by = request.user
                    item.questions = form.cleaned_data.get("questions", [])
                    item.published = request.POST.get("published") == "on"
                    item.save()
                    if item.published:
                        students = PortalUser.objects.filter(enrollments__class_section_id=item.class_section_id, enrollments__active=True, is_active=True).distinct()
                        for student in students:
                            _notify(student, request.user, "classwork_posted", f"New {item.get_kind_display().lower()}: {item.title}", item.class_section.display_label, "/portal/classwork/")
                    return redirect("/portal/classwork/?created=1")
            elif action in {"publish", "delete"}:
                item = get_object_or_404(ClassworkItem, pk=request.POST.get("item_id"), created_by=request.user)
                if not teaching_classes(request.user).filter(pk=item.class_section_id).exists():
                    return HttpResponseForbidden("This class is outside your teaching scope.")
                if action == "publish":
                    was_published = item.published
                    item.published = request.POST.get("published") == "1"
                    item.save(update_fields=("published", "updated_at"))
                    if item.published and not was_published:
                        students = PortalUser.objects.filter(enrollments__class_section_id=item.class_section_id, enrollments__active=True, is_active=True).distinct()
                        for student in students:
                            _notify(student, request.user, "classwork_posted", f"New {item.get_kind_display().lower()}: {item.title}", item.class_section.display_label, "/portal/classwork/")
                    message = "Classwork visibility updated."
                else:
                    item.delete()
                    message = "Classwork removed."
            elif action == "grade":
                submission = get_object_or_404(ClassworkSubmission.objects.select_related("item", "student"), pk=request.POST.get("submission_id"), item__created_by=request.user)
                if not teaching_classes(request.user).filter(pk=submission.item.class_section_id).exists():
                    return HttpResponseForbidden("This class is outside your teaching scope.")
                try:
                    score = Decimal(request.POST.get("score", ""))
                    if score < 0 or score > submission.item.max_score:
                        raise InvalidOperation
                except (InvalidOperation, TypeError):
                    message = "Enter a score within this classwork’s marks."
                else:
                    submission.score = score
                    submission.feedback = request.POST.get("feedback", "").strip()[:4000]
                    submission.status = ClassworkSubmission.Status.GRADED if request.POST.get("verdict") == "graded" else ClassworkSubmission.Status.REVISION
                    submission.save(update_fields=("score", "feedback", "status", "updated_at"))
                    _notify(submission.student, request.user, "grade_returned", f"Feedback available: {submission.item.title}", submission.feedback, "/portal/classwork/")
                    message = "Grade and feedback saved."
            elif action == "bulk_grade":
                raw_ids = request.POST.getlist("selected_submission")
                ids = [int(value) for value in raw_ids if value.isdigit()]
                submissions = list(ClassworkSubmission.objects.select_related("item", "student").filter(
                    pk__in=ids, item__created_by=request.user,
                    item__class_section__in=teaching_classes(request.user),
                    status=ClassworkSubmission.Status.SUBMITTED,
                ))
                if len({row.item_id for row in submissions}) != 1:
                    submissions = []
                feedback = request.POST.get("bulk_feedback", "").strip()[:4000]
                verdict = request.POST.get("bulk_verdict")
                try:
                    score = Decimal(request.POST.get("bulk_score", ""))
                    if verdict not in {"graded", "revision"} or not submissions or any(score < 0 or score > row.item.max_score for row in submissions):
                        raise InvalidOperation
                except (InvalidOperation, TypeError):
                    message = "Select submitted work and enter a valid score for every selected item."
                else:
                    with transaction.atomic():
                        for submission in submissions:
                            submission.score = score
                            submission.feedback = feedback
                            submission.status = ClassworkSubmission.Status.GRADED if verdict == "graded" else ClassworkSubmission.Status.REVISION
                            submission.save(update_fields=("score", "feedback", "status", "updated_at"))
                            _notify(submission.student, request.user, "grade_returned", f"Feedback available: {submission.item.title}", feedback, "/portal/classwork/")
                    message = f"Updated {len(submissions)} submission(s)."
            elif action == "macro":
                title = request.POST.get("macro_title", "").strip()[:100]
                body = request.POST.get("macro_body", "").strip()[:4000]
                if title and body:
                    FeedbackMacro.objects.update_or_create(teacher=request.user, title=title, defaults={"body": body, "is_active": True})
                    message = "Feedback macro saved."
                else:
                    message = "Enter a macro title and feedback text."
            elif action == "comment":
                item = get_object_or_404(ClassworkItem, pk=request.POST.get("item_id"), created_by=request.user)
                body = request.POST.get("body", "").strip()
                if body:
                    parent_id = request.POST.get("parent_id", "")
                    parent = ClassworkComment.objects.filter(pk=parent_id, classwork_item=item).first() if parent_id.isdigit() else None
                    comment = ClassworkComment.objects.create(classwork_item=item, author=request.user, parent=parent, body=body[:5000])
                    if parent and parent.author_id != request.user.pk:
                        _notify(parent.author, request.user, "classwork_comment", f"Reply on {item.title}", body, "/portal/classwork/")
                    else:
                        students = PortalUser.objects.filter(enrollments__class_section_id=item.class_section_id, enrollments__active=True, is_active=True).distinct()
                        for student in students:
                            _notify(student, request.user, "classwork_comment", f"Teacher comment: {item.title}", body, "/portal/classwork/")
                    message = "Comment posted."
                else:
                    message = "Write a message before posting."
            if form is None:
                form = ClassworkForm(teacher=request.user)
        else:
            form = ClassworkForm(teacher=request.user)
        items = ClassworkItem.objects.filter(created_by=request.user, class_section__in=teaching_classes(request.user)).select_related("class_section", "class_section__course").prefetch_related("submissions__student", "comments__author", "comments__replies__author")
        macros = FeedbackMacro.objects.filter(teacher=request.user, is_active=True)
        classes = teaching_classes(request.user)
    else:
        enrollments = Enrollment.objects.filter(student=request.user, active=True).select_related("class_section", "class_section__course")
        class_ids = enrollments.values("class_section_id")
        items = ClassworkItem.objects.filter(class_section_id__in=class_ids, published=True).filter(Q(opens_at__isnull=True) | Q(opens_at__lte=timezone.now())).select_related("class_section", "class_section__course", "created_by").prefetch_related("comments__author", "comments__replies__author")
        classes = [enrollment.class_section for enrollment in enrollments]
        macros = []
        if request.method == "POST":
            action = request.POST.get("action", "")
            item_id = request.POST.get("item_id", "")
            item = get_object_or_404(items, pk=item_id) if item_id.isdigit() else None
            if action == "submit" and item and hasattr(item,'native_programming'):
                return redirect('native_programming_assignment',assignment_id=item.native_programming.pk)
            if action == "submit" and item and item.kind != ClassworkItem.Kind.MATERIAL:
                existing = ClassworkSubmission.objects.filter(item=item, student=request.user).first()
                if existing and existing.status == ClassworkSubmission.Status.GRADED:
                    message = "This work has already been graded and returned."
                else:
                    response_text = request.POST.get("response", "").strip()[:10000]
                    answers = {}
                    if item.kind == ClassworkItem.Kind.QUIZ:
                        answers = {str(index): request.POST.get(f"answer_{index}", "").strip()[:4000] for index, _ in enumerate(item.questions, 1)}
                    elif request.FILES.get("attachment"):
                        file = request.FILES["attachment"]
                        if file.size > MAX_UPLOAD_SIZE:
                            message = "Your file must be 25 MB or smaller."
                    if not message:
                        if existing is None:
                            existing = ClassworkSubmission(item=item, student=request.user)
                        existing.response = response_text
                        existing.answers = answers
                        if request.FILES.get("attachment"):
                            existing.attachment = request.FILES["attachment"]
                        existing.submitted_at = timezone.now()
                        existing.is_late = bool(item.due_at and existing.submitted_at > item.due_at)
                        subjective = False
                        score = Decimal("0")
                        if item.kind == ClassworkItem.Kind.QUIZ:
                            for index, question in enumerate(item.questions, 1):
                                if question.get("type") == "multiple_choice":
                                    if answers.get(str(index), "") == question.get("correct"):
                                        score += Decimal(str(question.get("points", "1")))
                                else:
                                    subjective = True
                        if item.kind == ClassworkItem.Kind.QUIZ and not subjective:
                            existing.score = score
                            existing.status = ClassworkSubmission.Status.GRADED
                            existing.feedback = "Automatically graded."
                            _notify(request.user, item.created_by, "grade_returned", f"Quiz score: {item.title}", f"{score} / {item.max_score}", "/portal/classwork/")
                        else:
                            existing.status = ClassworkSubmission.Status.SUBMITTED
                            existing.score = score if item.kind == ClassworkItem.Kind.QUIZ and subjective else None
                            if item.kind == ClassworkItem.Kind.QUIZ and subjective:
                                existing.feedback = "Multiple-choice portion scored automatically; short answers need teacher review."
                            _notify(item.created_by, request.user, "classwork_submitted", f"Work submitted: {item.title}", request.user.get_full_name() or request.user.username, "/portal/classwork/")
                        existing.save()
                        message = "Your work was submitted."
            elif action == "comment" and item:
                body = request.POST.get("body", "").strip()
                if body:
                    parent_id = request.POST.get("parent_id", "")
                    parent = ClassworkComment.objects.filter(pk=parent_id, classwork_item=item).first() if parent_id.isdigit() else None
                    ClassworkComment.objects.create(classwork_item=item, author=request.user, parent=parent, body=body[:5000])
                    _notify(item.created_by, request.user, "classwork_comment", f"Student question: {item.title}", body, "/portal/classwork/")
                    message = "Comment posted."
                else:
                    message = "Write a message before posting."
        form = None

    item_list = list(items.order_by("topic", "due_at", "-created_at"))
    submissions = {}
    if role == PortalUser.Role.STUDENT:
        submissions = {submission.item_id: submission for submission in ClassworkSubmission.objects.filter(student=request.user, item__in=item_list)}
        for item in item_list:
            item.student_submission = submissions.get(item.pk)
            item.public_questions = _public_questions(item.questions)
            for index, question in enumerate(item.public_questions, 1):
                question["number"] = index
                question["answer"] = (item.student_submission.answers or {}).get(str(index), "") if item.student_submission else ""
            item.work_state = _work_state(item, item.student_submission)
    else:
        for item in item_list:
            item.public_questions = _public_questions(item.questions)
            item.pending_count = item.submissions.filter(status=ClassworkSubmission.Status.SUBMITTED).count()
            item.feedback_macros = macros
            item.feedback_macros = macros
    context = _dashboard_context(request, role, classwork_items=item_list, classwork_form=form, classes=classes, feedback_macros=macros, message=message, classwork_status_filter=request.GET.get("status", ""))
    return render(request, "classwork-hub.html", context)


def _work_state(item, submission):
    if submission and submission.status in {ClassworkSubmission.Status.SUBMITTED, ClassworkSubmission.Status.GRADED, ClassworkSubmission.Status.REVISION}:
        return "graded" if submission.status == ClassworkSubmission.Status.GRADED else "submitted" if submission.status == ClassworkSubmission.Status.SUBMITTED else "needs_revision"
    if item.due_at and item.due_at < timezone.now():
        return "overdue"
    return "upcoming"


@login_required(login_url="/portal/")
@require_GET
def classwork_attachment(request, item_id):
    role = _role(request)
    item = get_object_or_404(ClassworkItem, pk=item_id)
    if not _can_access_item(request.user, role, item) or not item.attachment:
        return HttpResponseForbidden("This classwork attachment is not available to your account.")
    filename = os.path.basename(item.attachment.name)
    return FileResponse(item.attachment.open("rb"), as_attachment=request.GET.get("download") == "1", filename=filename)


@login_required(login_url="/portal/")
@require_GET
def classwork_submission_file(request, submission_id):
    role = _role(request)
    submission = get_object_or_404(ClassworkSubmission.objects.select_related("item", "student"), pk=submission_id)
    allowed = (role == PortalUser.Role.TEACHER and _can_access_item(request.user, role, submission.item)) or (role == PortalUser.Role.STUDENT and submission.student_id == request.user.pk)
    if not allowed or not submission.attachment:
        return HttpResponseForbidden("This submission file is not available to your account.")
    return FileResponse(submission.attachment.open("rb"), as_attachment=True, filename=os.path.basename(submission.attachment.name))


@login_required(login_url="/portal/")
@require_GET
def notification_feed(request):
    notifications = PortalNotification.objects.filter(recipient=request.user).order_by("-created_at")[:30]
    return JsonResponse({"unread": PortalNotification.objects.filter(recipient=request.user, read_at__isnull=True).count(), "notifications": [{"id": item.pk, "kind": item.kind, "title": item.title, "message": item.message, "url": item.target_url, "createdAt": item.created_at.isoformat(), "read": item.read_at is not None} for item in notifications]})


@login_required(login_url="/portal/")
@require_POST
def notification_mark_read(request, notification_id):
    notification = PortalNotification.objects.filter(pk=notification_id, recipient=request.user, read_at__isnull=True).first()
    if notification:
        notification.read_at = timezone.now()
        notification.save(update_fields=("read_at",))
    return JsonResponse({"ok": True})


def _gradebook_rows(teacher, class_id=None):
    classes = teaching_classes(teacher)
    if class_id:
        classes = classes.filter(pk=class_id)
    rows = []
    for section in classes.select_related("course"):
        # IN deduplicates enrollment matches without DISTINCT on user NCLOB fields.
        enrolled_students = Enrollment.objects.filter(class_section=section, active=True).order_by().values('student_id')
        students = list(PortalUser.objects.filter(pk__in=enrolled_students, is_active=True, role=PortalUser.Role.STUDENT).order_by("last_name", "first_name", "username"))
        assignments = list(Assignment.objects.filter(created_by=teacher, class_section=section, published=True).select_related("assessment").order_by("due_at", "pk"))
        grouped = {}
        for assignment in assignments:
            key = ("daily", assignment.assessment_id or f"legacy-{assignment.pk}", assignment.lab_id)
            group = grouped.setdefault(key, {"kind": "Daily task", "title": assignment.assessment.title if assignment.assessment_id else assignment.title, "items": [], "due": assignment.due_at})
            group["items"].append(assignment)
            if assignment.due_at and (not group["due"] or assignment.due_at > group["due"]):
                group["due"] = assignment.due_at
        tests = list(SQLTest.objects.filter(created_by=teacher, class_section=section, published=True).prefetch_related("questions", "attempts__student", "attempts__answers").order_by("ends_at", "pk"))
        work = list(grouped.values()) + [{"kind": "Test", "title": test.title, "test": test, "due": test.ends_at} for test in tests]
        generic_items = list(ClassworkItem.objects.filter(created_by=teacher, class_section=section, published=True).prefetch_related("submissions__student").order_by("due_at", "pk"))
        work += [{"kind": item.get_kind_display(), "title": item.title, "classwork_item": item, "due": item.due_at} for item in generic_items if item.kind != ClassworkItem.Kind.MATERIAL]
        for student in students:
            for item in work:
                if "classwork_item" in item:
                    generic = item["classwork_item"]
                    submission = next((entry for entry in generic.submissions.all() if entry.student_id == student.pk), None)
                    maximum = generic.max_score
                    score = submission.score if submission else None
                    status = "Pending" if not submission or submission.status == ClassworkSubmission.Status.DRAFT else "Graded" if submission.status == ClassworkSubmission.Status.GRADED else "Needs revision" if submission.status == ClassworkSubmission.Status.REVISION else "Submitted"
                    feedback = submission.feedback if submission else ""
                    submitted_at = submission.submitted_at if submission else None
                    late = bool(submission and submission.is_late)
                elif item["kind"] == "Test":
                    test = item["test"]
                    attempt = next((entry for entry in test.attempts.all() if entry.student_id == student.pk), None)
                    maximum = test.total_marks
                    status = "Pending" if not attempt or not attempt.submitted_at else "Submitted" if attempt.score is None else "Graded"
                    score = attempt.score if attempt else None
                    feedback = " · ".join(answer.feedback for answer in attempt.answers.all() if answer.feedback) if attempt else ""
                    submitted_at = attempt.submitted_at if attempt else None
                    late = bool(attempt and attempt.submitted_at and test.ends_at and attempt.submitted_at > test.ends_at)
                else:
                    maximum = sum((Decimal(entry.max_score or 0) for entry in item["items"]), Decimal("0"))
                    submissions = [entry.submissions.filter(student=student).first() for entry in item["items"]]
                    submissions = [entry for entry in submissions if entry]
                    score_values = [entry.score for entry in submissions if entry.score is not None]
                    score = sum(score_values, Decimal("0")) if score_values else None
                    feedback = " · ".join(entry.feedback for entry in submissions if entry.feedback)
                    submitted_at = max((entry.submitted_at for entry in submissions), default=None)
                    late = any(entry.is_late for entry in submissions)
                    status = "Pending" if not submissions else "Graded" if all(entry.score is not None or entry.is_correct for entry in submissions) and len(submissions) == len(item["items"]) else "Submitted"
                rows.append({"class": section, "student": student, "kind": item["kind"], "title": item["title"], "due": item["due"], "status": status, "score": score, "maximum": maximum, "feedback": feedback, "submitted_at": submitted_at, "late": late})
    return rows


@login_required(login_url="/portal/")
@require_GET
def gradebook(request):
    role = _role(request)
    if role != PortalUser.Role.TEACHER:
        return HttpResponseForbidden("Teacher access required.")
    section_id = request.GET.get("class", "")
    rows = _gradebook_rows(request.user, int(section_id) if section_id.isdigit() else None)
    summary = {"items": len(rows), "pending": 0, "submitted": 0, "graded": 0, "late": 0}
    for row in rows:
        key = row["status"].lower()
        if key == "pending":
            summary["pending"] += 1
        elif key == "submitted":
            summary["submitted"] += 1
        elif key in {"graded", "needs revision"}:
            summary["graded"] += 1
        summary["late"] += int(row["late"])
    status_filter = request.GET.get("status", "")
    if status_filter:
        rows = [row for row in rows if row["status"].lower() == status_filter.lower()]
    if request.GET.get("export") == "csv":
        response = HttpResponse(content_type="text/csv; charset=utf-8")
        response["Content-Disposition"] = 'attachment; filename="class-gradebook.csv"'
        writer = csv.writer(response)
        writer.writerow(["Class", "Course", "Student", "Student ID", "Work type", "Title", "Status", "Score", "Maximum", "Late", "Due", "Submitted", "Feedback"])
        def safe_cell(value):
            text = str(value if value is not None else "")
            return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text
        for row in rows:
            writer.writerow([safe_cell(row["class"].display_label), safe_cell(row["class"].course.code), safe_cell(row["student"].get_full_name() or row["student"].username), safe_cell(row["student"].username), safe_cell(row["kind"]), safe_cell(row["title"]), safe_cell(row["status"]), row["score"] if row["score"] is not None else "", row["maximum"], "Yes" if row["late"] else "No", row["due"].isoformat() if row["due"] else "", row["submitted_at"].isoformat() if row["submitted_at"] else "", safe_cell(row["feedback"])])
        return response
    context = _dashboard_context(request, role, gradebook_rows=rows, gradebook_summary=summary, gradebook_classes=teaching_classes(request.user), gradebook_class=section_id, gradebook_status=status_filter, is_gradebook_page=True)
    return render(request, "gradebook.html", context)


@login_required(login_url="/portal/")
@require_GET
def classwork_calendar(request):
    role = _role(request)
    if role != PortalUser.Role.TEACHER:
        return HttpResponseForbidden("Teacher access required.")
    classes = teaching_classes(request.user)
    class_id = request.GET.get("class", "")
    if class_id.isdigit():
        classes = classes.filter(pk=class_id)
    start = timezone.localdate()
    try:
        requested = date.fromisoformat(request.GET.get("week", ""))
        start = requested - timedelta(days=requested.weekday())
    except ValueError:
        start -= timedelta(days=start.weekday())
    end = start + timedelta(days=7)
    start_dt = timezone.make_aware(datetime.combine(start, time.min))
    end_dt = start_dt + timedelta(days=7)
    class_ids = classes.values("pk")
    assignments = Assignment.objects.filter(created_by=request.user, class_section_id__in=class_ids, published=True, due_at__gte=start_dt, due_at__lt=end_dt).select_related("class_section", "class_section__course")
    tests = SQLTest.objects.filter(created_by=request.user, class_section_id__in=class_ids, published=True, ends_at__gte=start_dt, ends_at__lt=end_dt).select_related("class_section", "class_section__course")
    items = ClassworkItem.objects.filter(created_by=request.user, class_section_id__in=class_ids, published=True, due_at__gte=start_dt, due_at__lt=end_dt).select_related("class_section", "class_section__course")
    events = [{"title": item.title, "kind": "Daily task", "class_section": item.class_section, "due_at": item.due_at} for item in assignments]
    events += [{"title": item.title, "kind": "Test", "class_section": item.class_section, "due_at": item.ends_at} for item in tests]
    events += [{"title": item.title, "kind": item.get_kind_display(), "class_section": item.class_section, "due_at": item.due_at} for item in items]
    events.sort(key=lambda item: (item["due_at"] or timezone.now(), item["title"]))
    context = _dashboard_context(request, role, calendar_events=events, calendar_classes=teaching_classes(request.user), calendar_class=class_id, calendar_start=start, calendar_end=end - timedelta(days=1), previous_week=start - timedelta(days=7), next_week=start + timedelta(days=7), is_classwork_calendar_page=True)
    return render(request, "classwork-calendar.html", context)

