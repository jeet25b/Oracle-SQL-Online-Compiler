
from .daily_task_workflow import (ScheduleForm, stage_import, commit_import, review_context,
                                  submission_window_error, late_submission)


def _equivalent_answer_key(answer):
    """Match SQL answers by normalized whitespace and case, without changing stored text."""
    return " ".join(str(answer or "").split()).casefold()
from decimal import Decimal
import csv
import hashlib

from django import forms
from django.contrib.auth.decorators import login_required
from django.db import connection, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from .models import (
    AuditEvent, Assignment, DailyTaskAnswerDraft, ClassSection, CompilerLab, LabEnrollment, CompilerQueryHistory, Enrollment,
    PortalUser, ProjectExecution, SQLTest, Submission, TeacherAssignment, TestAnswer, TestAttempt,
)


def _eligible_lab_ids(student):
    rostered = LabEnrollment.objects.filter(active=True).values("lab_id")
    enrolled = LabEnrollment.objects.filter(student=student, active=True).values("lab_id")
    return CompilerLab.objects.filter(is_active=True).filter(Q(pk__in=enrolled) | ~Q(pk__in=rostered)).values("pk")


def _whole_task_members(queryset, user):
    scope = Q(pk__in=queryset.values("pk"))
    for assessment, section, lab in queryset.values_list("assessment_id", "class_section_id", "lab_id"):
        if assessment:
            scope |= Q(assessment_id=assessment, class_section_id=section, lab_id=lab)
    return Assignment.objects.filter(created_by=user).filter(scope)


def available_daily_tasks_for_student(student):
    """Resolve visibility from current class membership, including later enrollments."""
    return Assignment.objects.filter(Q(lab__isnull=True) | Q(lab_id__in=_eligible_lab_ids(student))).filter(
        published=True,
        class_section__is_active=True,
        class_section__enrollments__student=student,
        class_section__enrollments__student__is_active=True,
        class_section__enrollments__student__role=PortalUser.Role.STUDENT,
        class_section__enrollments__active=True,
    ).filter(Q(start_at__isnull=True) | Q(start_at__lte=timezone.now())).select_related("class_section__course")


@login_required(login_url="/portal/")
@require_GET
def student_daily_task_feed(request):
    from .portal_views import _active_portal_role
    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    completed_ids = set(Submission.objects.filter(
        student=request.user,
    ).filter(
        Q(is_correct=True) | ~Q(status__in=[Submission.Status.REVIEWED, Submission.Status.AUTO_GRADED]),
    ).values_list("assignment_id", flat=True))
    tasks = available_daily_tasks_for_student(request.user).order_by("pk").values(
        "pk", "title", "instructions", "general_instructions", "class_section__course__name",
        "class_section__name", "enabled_at", "starter_sql", "hint", "sample_schema", "tags", "max_score", "grading_mode",
    )
    return JsonResponse({"tasks": [
        {
            "id": item["pk"], "title": item["title"], "instructions": item["instructions"], "generalInstructions": item["general_instructions"],
            "starterSql": item["starter_sql"], "hint": item["hint"], "sampleSchema": item["sample_schema"], "tags": item["tags"],
            "course": item["class_section__course__name"],
            "className": item["class_section__name"],
            "enabledAt": item["enabled_at"].isoformat() if item["enabled_at"] else "",
            "maxScore": float(item["max_score"]) if item.get("max_score") is not None else 1.0,
            "gradingMode": item["grading_mode"],
        }
        for item in tasks if item["pk"] not in completed_ids
    ]}, headers={"Cache-Control": "no-store"})


@login_required(login_url="/portal/")
@require_GET
def daily_task_history(request):
    from .portal_views import _active_portal_role
    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    task_id = request.GET.get("task_id", "")
    task = available_daily_tasks_for_student(request.user).filter(
        pk=task_id if task_id.isdigit() else None,
    ).first()
    if not task:
        return JsonResponse({"error": "This question is not enabled for you."}, status=404)
    if Submission.objects.filter(assignment=task, student=request.user, is_correct=True).exists():
        return JsonResponse({"error": "Your answer is marked correct. Further attempts are locked."}, status=409)
    history = CompilerQueryHistory.objects.filter(student=request.user, status="success")
    requested_source = request.GET.get("source", "").strip()
    if requested_source in CompilerQueryHistory.Source.values:
        history = history.filter(source=requested_source)
    search = request.GET.get("q", "").strip()[:200]
    if search:
        history = history.filter(sql__icontains=search)
    before = request.GET.get("before", "")
    if before.isdigit():
        history = history.filter(pk__lt=int(before))
    records = list(history.order_by("-pk").values("id", "sql", "source", "executed_at")[:21])
    return JsonResponse({"statements": records[:20], "hasMore": len(records) > 20})


@login_required(login_url="/portal/")
@require_POST
def submit_daily_task_answer(request):
    import json

    from .portal_views import _active_portal_role
    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    task_id = str(payload.get("taskId", ""))
    history_id = str(payload.get("historyId", ""))
    if not task_id.isdigit() or (history_id and not history_id.isdigit()):
        return JsonResponse({"error": "Choose a daily task and provide an answer."}, status=400)
    task = available_daily_tasks_for_student(request.user).filter(pk=int(task_id)).first()
    if not task:
        return JsonResponse({"error": "This question is not currently enabled for you."}, status=404)
    window_error = submission_window_error(task)
    if window_error:
        return JsonResponse({"error": window_error}, status=403)
    if history_id:
        history = CompilerQueryHistory.objects.filter(
            pk=int(history_id), student=request.user,
            status=CompilerQueryHistory.ExecutionStatus.SUCCESS,
        ).first()
        if not history:
            return JsonResponse({"error": "That statement is not available in successful SQL history."}, status=404)
        answer = history.sql.strip()
    elif task.allow_unexecuted_statements:
        answer = str(payload.get("answer", "")).strip()
        try:
            from .assessment_sandbox import checked_statements
            statements = checked_statements(answer)
            if len(statements) != 1:
                return JsonResponse({"error": "Submit one SQL statement at a time."}, status=400)
            answer = statements[0]
        except ValueError as exc:
            return JsonResponse({"error": str(exc)}, status=400)
    else:
        answer = ""
    if not answer:
        return JsonResponse({"error": "Choose a successfully executed statement from SQL history."}, status=400)
    if len(answer) > 200000:
        return JsonResponse({"error": "The selected statement is too long to submit."}, status=400)
    if not (task.allow_unexecuted_statements and not history_id):
        from .assessment_sandbox import typed_assessment_run
        try:
            request._assessment_run = typed_assessment_run(request.user,'daily_task',int(task_id),[answer])
        except ValueError as exc:
            return JsonResponse({'error':str(exc)},status=409)

    now = timezone.now()
    with transaction.atomic():
        locked_tasks = Assignment.objects.select_for_update().filter(pk=int(task_id))
        task = next(iter(locked_tasks), None)
        if not task or not available_daily_tasks_for_student(request.user).filter(pk=int(task_id)).exists():
            return JsonResponse({"error": "This question is not currently enabled for you."}, status=404)
        now = timezone.now()
        window_error = submission_window_error(task, now)
        if window_error:
            return JsonResponse({"error": window_error}, status=403)
        from .daily_task_workflow import assessment_time_limit_error
        time_limit_error = assessment_time_limit_error(task, "daily_task", request.user, now)
        if time_limit_error:
            return JsonResponse({"error": time_limit_error}, status=403)
        locked_submissions = Submission.objects.select_for_update().only(
            "pk", "is_correct", "first_attempt_at", "submitted_at",
        ).filter(assignment=task, student=request.user)
        submission = next(iter(locked_submissions), None)
        if submission is None:
            submission = Submission.objects.create(
                assignment=task, student=request.user, answer="",
                first_attempt_at=now, last_attempt_at=now, submitted_at=now,
            )
        if submission.is_correct:
            return JsonResponse({"error": "Your answer is marked correct. Further attempts are locked."}, status=409)
        if submission.status == Submission.Status.DISPUTED:
            return JsonResponse({"error": "Your answer is under dispute review. Wait for your teacher’s response before retrying."}, status=409)
        submission.answer = answer
        submission.first_attempt_at = submission.first_attempt_at or submission.submitted_at or now
        submission.last_attempt_at = now
        submission.submitted_at = now
        submission.is_late = late_submission(task, now)
        submission.status = Submission.Status.SUBMITTED
        submission.reviewed_at = None
        submission.feedback = ""
        submission.score = None
        submission.dispute_message = ""
        submission.disputed_at = None
        submission.dispute_response = ""
        submission.dispute_resolved_at = None
        submission.save(update_fields=("is_late", "answer", "first_attempt_at", "last_attempt_at", "submitted_at", "status", "reviewed_at", "feedback", "score", "dispute_message", "disputed_at", "dispute_response", "dispute_resolved_at"))
        DailyTaskAnswerDraft.objects.filter(assignment=task, student=request.user).delete()
        from .classwork import _notify
        _notify(task.created_by, request.user, "classwork_submitted", f"Daily task submitted: {task.title}", request.user.get_full_name() or request.user.username, "/portal/daily-tasks/?view=review")
    grade = _apply_daily_auto_grade(request, task, submission)
    if grade:
        score_val = float(grade["score"])
        total_val = float(task.max_score)
        if grade["is_correct"]:
            message = f"Automatically evaluated: Correct! Score: {score_val:g}/{total_val:g} marks."
        else:
            fb = f" ({grade['feedback']})" if grade.get("feedback") else ""
            message = f"Automatically evaluated: Incorrect{fb}. Score: 0/{total_val:g} marks."
    else:
        score_val = None
        total_val = float(task.max_score)
        message = "Your answer was submitted for teacher review."
    return JsonResponse({
        "ok": True,
        "message": message,
        "evaluated": bool(grade),
        "isCorrect": grade["is_correct"] if grade else None,
        "score": score_val,
        "totalMarks": total_val,
        "feedback": grade["feedback"] if grade else "",
    })


@login_required(login_url="/portal/")
@require_POST
def save_daily_task_group(request, task_id):
    """Save progress across a mapped daily task without submitting it."""
    import json
    from .portal_views import _active_portal_role
    from .daily_task_workflow import assessment_time_limit_error, daily_task_mappings, daily_task_started_at, start_daily_task_timer

    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    anchor = available_daily_tasks_for_student(request.user).filter(pk=task_id).first()
    if not anchor:
        return JsonResponse({"error": "This daily task is not currently available."}, status=404)
    tasks = list(available_daily_tasks_for_student(request.user).filter(
        pk__in=daily_task_mappings(anchor).values("pk"),
    ).order_by("pk"))
    raw_answers = payload.get("answers", {})
    if not isinstance(raw_answers, dict) or len(raw_answers) > 200:
        return JsonResponse({"error": "Invalid task progress."}, status=400)
    allowed_ids = {str(task.pk) for task in tasks}
    if any(str(key) not in allowed_ids for key in raw_answers):
        return JsonResponse({"error": "An answer does not belong to this task."}, status=400)
    locked_task_ids = set(Submission.objects.filter(
        assignment__in=tasks, student=request.user,
    ).filter(Q(is_correct=True) | Q(status=Submission.Status.DISPUTED)).values_list("assignment_id", flat=True))
    if len(locked_task_ids) >= len(tasks):
        return JsonResponse({"error": "This task is locked and can no longer be edited."}, status=409)

    now = timezone.now()
    for task in tasks:
        error = submission_window_error(task, now)
        if error:
            return JsonResponse({"error": error}, status=403)
    if anchor.duration_minutes and not daily_task_started_at(anchor, request.user):
        start_daily_task_timer(anchor, request.user, now)
    time_error = assessment_time_limit_error(anchor, "daily_task", request.user, now)
    if time_error:
        return JsonResponse({"error": time_error}, status=403)

    progress = {}
    for task in tasks:
        answer = str(raw_answers.get(str(task.pk), "") or "")
        if len(answer) > 200000:
            return JsonResponse({"error": f"{task.title}: answers must be 200,000 characters or fewer."}, status=400)
        progress[task.pk] = answer
    saved_task_ids = []
    with transaction.atomic():
        for task in tasks:
            if task.pk in locked_task_ids:
                continue
            DailyTaskAnswerDraft.objects.update_or_create(
                assignment=task,
                student=request.user,
                defaults={"answer": progress[task.pk], "is_executed": False, "updated_at": now},
            )
            saved_task_ids.append(task.pk)
    return JsonResponse({"ok": True, "savedTaskIds": saved_task_ids, "message": "Task progress saved. It has not been submitted."})


@login_required(login_url="/portal/")
@require_POST
def submit_daily_task_group(request, task_id):
    """Submit every question in one class/lab task mapping, including blanks."""
    import json
    from .portal_views import _active_portal_role
    from .daily_task_workflow import daily_task_mappings, daily_task_started_at, start_daily_task_timer

    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    anchor = available_daily_tasks_for_student(request.user).filter(pk=task_id).first()
    if not anchor:
        return JsonResponse({"error": "This daily task is not currently available."}, status=404)
    tasks = list(available_daily_tasks_for_student(request.user).filter(
        pk__in=daily_task_mappings(anchor).values("pk"),
    ).select_related("class_section__course").order_by("pk"))
    if not tasks:
        return JsonResponse({"error": "No questions are available in this task."}, status=404)
    raw_answers = payload.get("answers", {})
    if not isinstance(raw_answers, dict) or len(raw_answers) > 200:
        return JsonResponse({"error": "Invalid task answers."}, status=400)
    allowed_ids = {str(task.pk) for task in tasks}
    if any(str(key) not in allowed_ids for key in raw_answers):
        return JsonResponse({"error": "An answer does not belong to this task."}, status=400)
    now = timezone.now()
    for task in tasks:
        error = submission_window_error(task, now)
        if error:
            return JsonResponse({"error": error}, status=403)
    if anchor.duration_minutes and not daily_task_started_at(anchor, request.user):
        start_daily_task_timer(anchor, request.user, now)
    timer_started_at = daily_task_started_at(anchor, request.user)
    timer_expired = bool(anchor.duration_minutes and timer_started_at and
                         (now - timer_started_at).total_seconds() >= anchor.duration_minutes * 60)

    posted_answers = {}
    if not timer_expired:
        from .assessment_sandbox import checked_statements
        for task in tasks:
            raw = str(raw_answers.get(str(task.pk), "") or "").strip()
            if raw and task.allow_unexecuted_statements:
                try:
                    statements = checked_statements(raw)
                except ValueError as exc:
                    return JsonResponse({"error": f"{task.title}: {exc}"}, status=400)
                if len(statements) != 1:
                    return JsonResponse({"error": f"{task.title}: submit one SQL statement at a time."}, status=400)
                posted_answers[task.pk] = statements[0]

    # Recover the per-question association from a Run task SQL batch.
    batch_answers = {}
    group_ids = [task.pk for task in tasks]
    batch_runs = ProjectExecution.objects.filter(
        owner=request.user, activity_kind="daily_task", activity_id__in=group_ids,
    ).order_by("-pk")[:100]
    for batch_run in reversed(list(batch_runs)):
        statement_question_ids = (batch_run.workspace_state or {}).get("statementQuestionIds", {})
        allowed_task_ids = {task.pk for task in tasks}
        for result in batch_run.results:
            question_id = statement_question_ids.get(str(result.get("index")))
            try:
                question_id = int(question_id)
            except (TypeError, ValueError):
                continue
            if question_id not in allowed_task_ids or result.get("status") != "success" or result.get("inputMethod") != "typed":
                continue
            statement = str(result.get("statement") or "").strip()
            if statement:
                batch_answers[question_id] = statement

    submissions_to_grade = []
    submitted_any = False
    results = []
    with transaction.atomic():
        for task in tasks:
            submission_query = Submission.objects.filter(assignment=task, student=request.user)
            if connection.features.has_select_for_update:
                current = next(iter(submission_query.select_for_update()), None)
            else:
                current = submission_query.first()
            if current and (current.is_correct or current.status == Submission.Status.DISPUTED):
                results.append({"taskId": task.pk, "state": current.review_state, "isCorrect": current.is_correct,
                                "score": float(current.score) if current.score is not None else None,
                                "feedback": current.feedback, "answered": bool(current.answer)})
                continue
            draft = DailyTaskAnswerDraft.objects.filter(assignment=task, student=request.user).first()
            if timer_expired:
                # Once the timer expires, accept only progress already persisted before timeout.
                answer = (draft.answer if draft else (current.answer if current else "")) or ""
                if not task.allow_unexecuted_statements and draft and not draft.is_executed:
                    answer = current.answer if current else ""
            elif task.allow_unexecuted_statements:
                answer = (draft.answer if draft else (current.answer if current else "")) or ""
                answer = posted_answers.get(task.pk, batch_answers.get(task.pk, answer))
            else:
                answer = batch_answers.get(task.pk, (draft.answer if draft and draft.is_executed else (current.answer if current else ""))) or ""
            answer = answer.strip()[:200000]
            current = current or Submission(assignment=task, student=request.user)
            current.answer = answer
            current.first_attempt_at = current.first_attempt_at or current.submitted_at or now
            current.last_attempt_at = now
            current.submitted_at = now
            current.is_late = late_submission(task, now)
            current.is_correct = False
            current.reviewed_at = None
            current.score = None
            current.feedback = "No answer submitted." if not answer else ""
            current.status = Submission.Status.SUBMITTED
            current.dispute_message = ""
            current.disputed_at = None
            current.dispute_response = ""
            current.dispute_resolved_at = None
            current.save()
            submitted_any = True
            from .classwork import _notify
            _notify(task.created_by, request.user, "classwork_submitted", f"Daily task submitted: {task.title}", request.user.get_full_name() or request.user.username, "/portal/daily-tasks/?view=review")
            if task.allow_unexecuted_statements or not draft or draft.is_executed:
                DailyTaskAnswerDraft.objects.filter(assignment=task, student=request.user).delete()
            if answer:
                submissions_to_grade.append((task, current))
            elif task.grading_mode != Assignment.GradingMode.MANUAL:
                current.is_correct = False
                current.score = Decimal("0")
                current.status = Submission.Status.AUTO_GRADED
                current.reviewed_at = now
                current.save(update_fields=("is_correct", "score", "status", "reviewed_at"))
            results.append({
                "taskId": task.pk,
                "state": current.review_state,
                "isCorrect": current.is_correct if current.status != Submission.Status.SUBMITTED else None,
                "score": float(current.score) if current.score is not None else None,
                "feedback": current.feedback,
                "answered": bool(answer),
            })

    for task, submission in submissions_to_grade:
        if task.grading_mode != Assignment.GradingMode.MANUAL:
            grade = _apply_daily_auto_grade(request, task, submission)
            if grade:
                state = "completed" if grade["is_correct"] else "revision"
                results = [dict(row, state=state, isCorrect=grade["is_correct"], score=float(grade["score"]), feedback=grade.get("feedback", "")) if row["taskId"] == task.pk else row for row in results]
    if submitted_any:
        from .classwork import _notify
        _notify(anchor.created_by, request.user, "classwork_submitted", f"Daily task submitted: {anchor.assessment.title if anchor.assessment_id else anchor.title}", request.user.get_full_name() or request.user.username, "/portal/daily-tasks/?view=review")
    unanswered = sum(1 for row in results if not row.get("answered", True))
    return JsonResponse({
        "ok": True,
        "message": f"Task submitted. {unanswered} question(s) were left unanswered." if unanswered else "Task submitted successfully.",
        "questions": results,
    })


@login_required(login_url="/portal/")
@require_POST
def submit_latest_sqlcl_daily_task_answer(request):
    """Submit the student's latest successful SQLCL execution for one task."""
    import json

    from .portal_views import _active_portal_role
    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid request."}, status=400)
    task_id = str(payload.get("taskId", ""))
    if not task_id.isdigit():
        return JsonResponse({"error": "Choose a daily task first."}, status=400)

    task_id = int(task_id)
    now = timezone.now()
    with transaction.atomic():
        # Lock just the task row, then re-check current enrollment and publication.
        locked_tasks = Assignment.objects.select_for_update().filter(pk=task_id)
        task = next(iter(locked_tasks), None)
        if not task or not available_daily_tasks_for_student(request.user).filter(pk=task_id).exists():
            return JsonResponse({"error": "This question is not currently enabled for you."}, status=404)
        now = timezone.now()
        window_error = submission_window_error(task, now)
        if window_error:
            return JsonResponse({"error": window_error}, status=403)
        from .daily_task_workflow import assessment_time_limit_error
        time_limit_error = assessment_time_limit_error(task, "daily_task", request.user, now)
        if time_limit_error:
            return JsonResponse({"error": time_limit_error}, status=403)
        locked_submissions = Submission.objects.select_for_update().only(
            "pk", "is_correct", "first_attempt_at", "submitted_at",
        ).filter(assignment=task, student=request.user)
        submission = next(iter(locked_submissions), None)
        created = submission is None
        if submission is None:
            submission = Submission.objects.create(
                assignment=task, student=request.user, answer="",
                first_attempt_at=now, last_attempt_at=now, submitted_at=now,
            )
        if submission.is_correct:
            return JsonResponse({"error": "Your answer is marked correct. Further attempts are locked."}, status=409)
        if submission.status == Submission.Status.DISPUTED:
            return JsonResponse({"error": "Your answer is under dispute review. Wait for your teacher’s response before retrying."}, status=409)
        statement = CompilerQueryHistory.objects.filter(
            student=request.user,
            source=CompilerQueryHistory.Source.SQLPLUS,
            status=CompilerQueryHistory.ExecutionStatus.SUCCESS,
        ).order_by("-executed_at", "-pk").first()
        if not statement:
            if created:
                submission.delete()
            return JsonResponse({"error": "No successful SQLCL statement is available yet. Execute a statement in SQLCL first."}, status=404)
        submission.answer = statement.sql
        submission.first_attempt_at = submission.first_attempt_at or submission.submitted_at or now
        submission.last_attempt_at = now
        submission.submitted_at = now
        submission.is_late = late_submission(task, now)
        submission.status = Submission.Status.SUBMITTED
        submission.reviewed_at = None
        submission.feedback = ""
        submission.score = None
        submission.dispute_message = ""
        submission.disputed_at = None
        submission.dispute_response = ""
        submission.dispute_resolved_at = None
        submission.save(update_fields=("is_late", "answer", "first_attempt_at", "last_attempt_at", "submitted_at", "status", "reviewed_at", "feedback", "score", "dispute_message", "disputed_at", "dispute_response", "dispute_resolved_at"))
    grade = _apply_daily_auto_grade(request, task, submission)
    if grade:
        score_val = float(grade["score"])
        total_val = float(task.max_score)
        if grade["is_correct"]:
            message = f"Automatically evaluated: Correct! Score: {score_val:g}/{total_val:g} marks."
        else:
            fb = f" ({grade['feedback']})" if grade.get("feedback") else ""
            message = f"Automatically evaluated: Incorrect{fb}. Score: 0/{total_val:g} marks."
    else:
        score_val = None
        total_val = float(task.max_score)
        message = "Latest successful SQLCL statement submitted for teacher review."
    return JsonResponse({
        "ok": True,
        "message": message,
        "evaluated": bool(grade),
        "isCorrect": grade["is_correct"] if grade else None,
        "score": score_val,
        "totalMarks": total_val,
        "feedback": grade["feedback"] if grade else "",
    })


def _available_tests_for_student(student, now=None):
    from .portal_views import _test_schedule_is_open

    now = now or timezone.now()
    enrolled_classes = Enrollment.objects.filter(
        student=student, active=True, class_section__is_active=True,
    ).values("class_section_id")
    test_ids = SQLTest.objects.filter(Q(lab__isnull=True) | Q(lab_id__in=_eligible_lab_ids(student))).filter(published=True).filter(
        Q(class_section_id__in=enrolled_classes)
        | Q(
            class_section__isnull=True,
            course__classes__is_active=True,
            course__classes__enrollments__student=student,
            course__classes__enrollments__student__is_active=True,
            course__classes__enrollments__student__role=PortalUser.Role.STUDENT,
            course__classes__enrollments__active=True,
        )
    ).order_by().values("pk")
    tests = SQLTest.objects.filter(pk__in=test_ids).select_related(
        "course", "class_section",
    ).prefetch_related("questions").order_by("pk")
    return [test for test in tests if
            (not test.starts_at or now >= test.starts_at)
            and (not (test.late_until or test.ends_at) or now <= (test.late_until or test.ends_at))
            and _test_schedule_is_open(test, now)]


def ordered_test_questions(test, student):
    """Return a stable, student-specific question order for a test."""
    questions = list(test.questions.all())
    if len(questions) < 2:
        return questions
    return sorted(
        questions,
        key=lambda question: hashlib.sha256(
            f"{test.pk}:{student.pk}:{question.pk}".encode("utf-8")
        ).digest(),
    )


@login_required(login_url="/portal/")
@require_GET
def student_test_feed(request):
    from .portal_views import _active_portal_role
    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    tests = _available_tests_for_student(request.user)
    attempts = {
        attempt.test_id: attempt
        for attempt in TestAttempt.objects.filter(student=request.user, test__in=tests)
        .prefetch_related("answers")
    }
    items = []
    for test in tests:
        attempt = attempts.get(test.pk)
        if attempt and attempt.submitted_at:
            continue
        saved_answers = {answer.question_id: answer for answer in attempt.answers.all()} if attempt else {}
        for question in ordered_test_questions(test, request.user):
            saved = saved_answers.get(question.pk)
            completed = bool(saved and saved.answer.strip() and (
                test.grading_mode == SQLTest.GradingMode.MANUAL or saved.is_correct is True
            ))
            if completed:
                continue
            items.append({
                "testId": test.pk,
                "testTitle": test.title,
                "questionId": question.pk,
                "position": question.position,
                "prompt": question.prompt,
                "allowTypedAnswer": test.allow_typed_answer,
                "completed": False,
                "isCorrect": saved.is_correct if saved else None,
            })
    return JsonResponse({"items": items}, headers={"Cache-Control": "no-store"})


def _submit_test_history_answer(request, test_id, question_id, history=None, answer_text=""):
    from .portal_views import _grade_sql_test_answers

    now = timezone.now()
    test = next((item for item in _available_tests_for_student(request.user, now) if item.pk == test_id), None)
    if not test:
        return JsonResponse({"error": "This test is not currently available."}, status=404)
    from .daily_task_workflow import assessment_time_limit_error
    time_limit_error = assessment_time_limit_error(test, "test", request.user, now)
    if time_limit_error:
        return JsonResponse({"error": time_limit_error}, status=403)
    question = test.questions.filter(pk=question_id).first()
    if not question:
        return JsonResponse({"error": "This question does not belong to the selected test."}, status=404)
    if history is not None:
        answer_text = history.sql
    answer_text = str(answer_text or "").strip()
    if not answer_text:
        return JsonResponse({"error": "Enter an answer or choose a successful SQL history statement."}, status=400)
    if len(answer_text) > 200000:
        return JsonResponse({"error": "The answer is too long to submit."}, status=400)
    if history is None and not test.allow_typed_answer:
        return JsonResponse({"error": "Typing answers is disabled for this test. Choose a successful SQL history statement."}, status=403)
    from .assessment_sandbox import executed_test_run
    try:
        request._assessment_run = executed_test_run(request.user,test,[answer_text])
    except ValueError as exc:
        return JsonResponse({'error':str(exc)},status=409)

    grade = None
    if test.grading_mode != SQLTest.GradingMode.MANUAL:
        try:
            grade = _grade_sql_test_answers(request, test, [question], {question.pk: answer_text}).get(question.pk)
        except Exception as error:
            return JsonResponse({"error": f"Automatic evaluation could not run: {str(error)[:300]}"}, status=503)

    with transaction.atomic():
        attempt, _ = TestAttempt.objects.get_or_create(test=test, student=request.user)
        attempt = TestAttempt.objects.select_for_update().get(pk=attempt.pk)
        if attempt.submitted_at:
            return JsonResponse({"error": "This test has already been submitted."}, status=409)
        TestAnswer.objects.update_or_create(
            attempt=attempt,
            question=question,
            defaults={
                "answer": answer_text,
                "is_correct": grade.get("is_correct") if grade else None,
                "score": grade.get("score") if grade else None,
                "feedback": grade.get("feedback", "") if grade else "",
            },
        )
        answers = list(attempt.answers.all())
        all_answered = len(answers) == test.questions.count() and all(answer.answer.strip() for answer in answers)
        all_correct = all(answer.is_correct is True for answer in answers)
        completed = all_answered and (test.grading_mode == SQLTest.GradingMode.MANUAL or all_correct)
        if completed:
            attempt.submitted_at = now
            attempt.status = "submitted"
            attempt.score = sum((answer.score or 0 for answer in answers), Decimal("0")) if test.grading_mode != SQLTest.GradingMode.MANUAL else None
            attempt.save(update_fields=("submitted_at", "status", "score"))
    is_correct = grade.get("is_correct") if grade else None
    if grade:
        message = "Correct." if is_correct else "Incorrect. Choose another successful statement and try again."
    else:
        message = "Answer saved. Continue to the next test question."
    return JsonResponse({
        "ok": True, "message": message, "isCorrect": is_correct,
        "questionCompleted": bool(grade is None or is_correct), "testCompleted": completed,
    })


@login_required(login_url="/portal/")
@require_POST
def submit_test_history_answer(request):
    import json
    from .portal_views import _active_portal_role
    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
        test_id = int(payload.get("testId") or 0)
        question_id = int(payload.get("questionId") or 0)
        raw_history_id = str(payload.get("historyId") or "")
        answer_text = str(payload.get("answer") or "")
    except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Choose a test, question, and successful history statement."}, status=400)
    if not test_id or not question_id or (not raw_history_id and not answer_text.strip()):
        return JsonResponse({"error": "Choose a test question and provide an answer."}, status=400)
    if raw_history_id:
        if not raw_history_id.isdigit():
            return JsonResponse({"error": "Choose a valid successful history statement."}, status=400)
        history = CompilerQueryHistory.objects.filter(
            pk=int(raw_history_id), student=request.user,
            status=CompilerQueryHistory.ExecutionStatus.SUCCESS,
        ).first()
        if not history:
            return JsonResponse({"error": "That statement is not available in successful SQL history."}, status=404)
        return _submit_test_history_answer(request, test_id, question_id, history=history)
    return _submit_test_history_answer(request, test_id, question_id, answer_text=answer_text)


@login_required(login_url="/portal/")
@require_POST
def submit_latest_sqlcl_test_answer(request):
    import json
    from .portal_views import _active_portal_role
    if _active_portal_role(request) != PortalUser.Role.STUDENT:
        return JsonResponse({"error": "Student access required."}, status=403)
    try:
        payload = json.loads(request.body or b"{}")
        test_id, question_id = int(payload.get("testId") or 0), int(payload.get("questionId") or 0)
    except (ValueError, TypeError, json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Choose a test and question first."}, status=400)
    history = CompilerQueryHistory.objects.filter(
        student=request.user,
        source=CompilerQueryHistory.Source.SQLPLUS,
        status=CompilerQueryHistory.ExecutionStatus.SUCCESS,
    ).order_by("-executed_at", "-pk").first()
    if not history:
        return JsonResponse({"error": "No successful SQLCL statement is available yet."}, status=404)
    return _submit_test_history_answer(request, test_id, question_id, history)


class DailyTaskForm(ScheduleForm):
    field_order = ["class_sections", "lab", "title", "general_instructions", "instructions", "question_file", "tags", "hint", "sample_schema", "schema_file", "grading_mode", "expected_sql", "verification_sql", "duration_minutes", "start_at", "due_at", "late_policy", "published"]
    tags = forms.CharField(required=False, max_length=300)
    hint = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 2}))
    sample_schema = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}), label="Sample-table setup SQL (optional)", help_text="Runs once in each daily-task sandbox. Prefix notes with --.")
    schema_file = forms.FileField(required=False, label="Upload sample-table setup code (.sql or .txt)", help_text="Optional UTF-8 SQL/TXT file, up to 100 KB; executed once when the sandbox starts.", widget=forms.ClearableFileInput(attrs={"accept": ".sql,.txt"}))
    class_sections = forms.ModelMultipleChoiceField(
        queryset=ClassSection.objects.none(), label="Classes",
        widget=forms.SelectMultiple(attrs={"size": 7, "data-daily-class-select": ""}),
    )
    lab = forms.ModelChoiceField(
        queryset=CompilerLab.objects.none(), required=False,
        label="Lab (optional)", empty_label="Whole selected classes",
        help_text="For a lab task, select one class and one of its labs. Leave blank for a whole-class task.",
    )
    title = forms.CharField(max_length=200)
    instructions = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 5}), label="Questions")
    general_instructions = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}), label="Instructions", max_length=200000)
    question_file = forms.FileField(required=False, label="Upload questions", widget=forms.ClearableFileInput(attrs={"accept": ".txt,.csv,.docx"}))
    grading_mode = forms.ChoiceField(required=False, choices=Assignment.GradingMode.choices, initial=Assignment.GradingMode.RESULT_MATCH, label="Default grading method")
    expected_sql = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}), label="Default reference SQL (optional)", help_text="Set or adjust each question's grading and reference answer in the preview before saving.")
    verification_sql = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}), label="Verification SQL (optional)", help_text="Run calls and checks after the answer. Required for stored programs and triggers; use the same test inputs for both solutions.")
    published = forms.BooleanField(required=False, label="Enable questions for students")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Drafts are private content. Audience and schedule are set at mapping time.
        for name in ("class_sections", "lab", "start_at", "due_at", "late_until", "late_policy", "published"):
            self.fields.pop(name, None)

    def clean(self):
        from .question_import import parse_upload, parse_text
        data = super().clean()
        lab = data.get("lab")
        classes = list(data.get("class_sections", []))
        if lab and (len(classes) != 1 or classes[0].pk != lab.class_section_id):
            self.add_error("lab", "Select exactly one class and a lab belonging to that class.")
        text = data.get("instructions", "").strip()
        upload = data.get("question_file")
        questions = []
        pasted_questions = []
        if text:
            try:
                pasted_questions = parse_text(text)
            except ValueError as error:
                self.add_error("instructions", str(error))
        if upload:
            try:
                questions = parse_upload(upload)
            except ValueError as error:
                self.add_error("question_file", str(error))
        if not text and not questions and not self.errors:
            self.add_error("instructions", "Enter a question or upload a question file.")
        schema_file = data.get("schema_file")
        if schema_file:
            from pathlib import Path
            if schema_file.size > 100000 or Path(schema_file.name).suffix.lower() not in {".sql", ".txt"}:
                self.add_error("schema_file", "Use a SQL or TXT schema file up to 100 KB.")
            else:
                try:
                    data["sample_schema"] = (data.get("sample_schema", "") + "\n" + schema_file.read().decode("utf-8-sig")).strip()
                except UnicodeDecodeError:
                    self.add_error("schema_file", "Schema files must use UTF-8 text.")
        if len(pasted_questions + questions) > 200:
            self.add_error("question_file" if upload else "instructions", "Preview at most 200 questions at a time.")
        data["question_records"] = pasted_questions + questions
        data["questions"] = [item["prompt"] for item in data["question_records"]]
        data["instructions"] = text
        return data


def _evaluate_daily_answer(request, task, answer):
    """Run the same safe, reference-based grading used by SQL tests."""
    from types import SimpleNamespace
    from .portal_views import _grade_sql_test_answers

    test = SimpleNamespace(grading_mode=task.grading_mode, sample_schema=task.sample_schema)
    question = SimpleNamespace(pk=task.pk, expected_sql=task.expected_sql, verification_sql=task.verification_sql, marks=task.max_score)
    return _grade_sql_test_answers(request, test, [question], {task.pk: answer}).get(task.pk)


def _apply_daily_auto_grade(request, task, submission):
    if task.grading_mode == Assignment.GradingMode.MANUAL:
        return None
    attempt_time = submission.last_attempt_at
    if task.grading_mode == Assignment.GradingMode.RESULT_MATCH:
        from .test_reevaluation import queue_daily_submission
        Submission.objects.filter(pk=submission.pk, last_attempt_at=attempt_time).update(
            status=Submission.Status.SUBMITTED, feedback="Queued for automatic grading. Your answer is saved.")
        queue_daily_submission(task, submission, request.user)
        return None
    try:
        grade = _evaluate_daily_answer(request, task, submission.answer)
        if grade is None:
            return None
        Submission.objects.filter(pk=submission.pk, last_attempt_at=attempt_time).update(
            is_correct=grade["is_correct"], status=Submission.Status.AUTO_GRADED,
            score=grade["score"], feedback=grade["feedback"], reviewed_at=timezone.now(),
        )
        return grade
    except Exception:
        Submission.objects.filter(pk=submission.pk, last_attempt_at=attempt_time).update(
            status=Submission.Status.SUBMITTED,
            feedback="Automatic evaluation could not connect to Oracle. Your answer was saved for teacher review.",
            reviewed_at=None,
        )
        return None


def _daily_task_report(teacher):
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="daily-task-report.csv"'
    response["Cache-Control"] = "no-store"
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Question ID", "Question", "Course", "Class", "Enabled", "Question date",
                     "Student username", "Student name", "Submission status", "Result", "Score",
                     "Maximum score", "First attempt", "Last attempt"])

    def date(value):
        return timezone.localtime(value).isoformat() if value else ""

    def safe(value):
        # Keep user-entered labels from becoming spreadsheet formulas.
        text = str(value)
        return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text

    tasks = Assignment.objects.filter(created_by=teacher).select_related("class_section__course", "assessment", "lab").prefetch_related(
        "submissions__student", "class_section__enrollments__student",
    ).order_by("pk")
    for task in tasks:
        submissions = {item.student_id: item for item in task.submissions.all()}
        students = {item.student_id: item.student for item in task.class_section.enrollments.all()
                    if item.active and item.student.is_active and item.student.role == PortalUser.Role.STUDENT}
        students.update({item.student_id: item.student for item in submissions.values()})
        for student in sorted(students.values(), key=lambda item: item.username):
            submission = submissions.get(student.pk)
            result = ""
            if submission and submission.status in {Submission.Status.AUTO_GRADED, Submission.Status.REVIEWED}:
                result = "Correct" if submission.is_correct else "Incorrect"
            writer.writerow([safe(value) for value in [
                task.pk, task.title, task.class_section.course.name, task.class_section.name,
                "Yes" if task.published else "No", date(task.enabled_at), student.username,
                student.get_full_name(), submission.get_status_display() if submission else "Not submitted",
                result, submission.score if submission and submission.score is not None else "", task.max_score,
                date(submission.first_attempt_at or submission.submitted_at) if submission else "",
                date(submission.last_attempt_at or submission.submitted_at) if submission else "",
            ]])
    return response


@login_required(login_url="/portal/")
@require_http_methods(["GET", "POST"])
def daily_tasks(request):
    from .portal_views import (_active_portal_role, _available_portal_roles, _dashboard_path,
                               _dashboard_navigation_items, _global_default_accent, _render_dashboard)
    role = _active_portal_role(request)
    if role not in (PortalUser.Role.TEACHER, PortalUser.Role.STUDENT):
        return redirect("/portal/")
    teacher = role == PortalUser.Role.TEACHER
    if request.method == "GET" and request.GET.get("report") == "csv":
        if not teacher:
            return HttpResponse("Teacher access required.", status=403)
        return _daily_task_report(request.user)
    form = None
    message = ""
    preview = None
    stage_token = ""
    if teacher:
        # DISTINCT across a joined Course also compares its NCLOB description on Oracle.
        # A membership subquery deduplicates class IDs without comparing text columns.
        assigned_classes = TeacherAssignment.objects.filter(teacher=request.user).values("class_section_id")
        classes = ClassSection.objects.filter(pk__in=assigned_classes, is_active=True).select_related("course").order_by(
            "course__name", "name", "branch", "semester", "section", "group",
        )
        if request.method == "POST" and request.POST.get("action") == "commit_import":
            preview, message = commit_import(request, classes)
            stage_token = request.POST.get("stage_token", "")
            if not message:
                return redirect("/portal/daily-tasks/")
        if request.method == "POST" and request.POST.get("action") in {
            "delete_selected", "delete_all", "disable_selected", "disable_all",
            "enable_selected", "enable_all",
            "configure_grading_selected", "configure_grading_all",
            "set_marks_selected", "set_marks_all",
        }:
            action = request.POST["action"]
            selected_action = action in {"delete_selected", "disable_selected", "enable_selected", "configure_grading_selected", "set_marks_selected"}
            with transaction.atomic():
                owned_tasks = Assignment.objects.filter(created_by=request.user)
                if selected_action:
                    raw_ids = request.POST.getlist("task_ids")
                    if not raw_ids or any(not value.isdigit() for value in raw_ids):
                        message = "Select at least one daily question first."
                    else:
                        selected_ids = {int(value) for value in raw_ids}
                        owned_tasks = owned_tasks.filter(pk__in=selected_ids)
                if not message:
                    locked_ids = list(owned_tasks.select_for_update().order_by("pk").values_list("pk", flat=True))
                    if selected_action and set(locked_ids) != selected_ids:
                        message = "One or more selected questions could not be found or are not yours to manage. Nothing was changed."
                    elif not locked_ids:
                        message = "There are no daily questions to manage."
                    elif action in {"configure_grading_selected", "configure_grading_all"}:
                        mode = request.POST.get("grading_mode", Assignment.GradingMode.MANUAL)
                        if mode not in Assignment.GradingMode.values:
                            message = "Choose a valid evaluation method."
                        else:
                            tasks_to_update = list(owned_tasks.order_by("pk"))
                            missing_reference = [task for task in tasks_to_update if mode != Assignment.GradingMode.MANUAL and not task.expected_sql.strip()]
                            if missing_reference:
                                message = f"Automatic evaluation was not applied. Add a reference SQL answer to all {len(missing_reference)} selected question(s) first."
                            elif mode == Assignment.GradingMode.RESULT_MATCH:
                                from .portal_views import _is_supported_auto_grade_query
                                if any(not _is_supported_auto_grade_query(task.expected_sql) for task in tasks_to_update):
                                    message = "Automatic result comparison was not applied. Each selected question must have a single supported reference statement (SELECT, CREATE TABLE, INSERT, UPDATE, or DELETE)."
                            if not message:
                                owned_tasks.update(grading_mode=mode)
                                AuditEvent.objects.create(
                                    actor=request.user,
                                    action="daily_tasks_bulk_grading_configured",
                                    target=f"teacher:{request.user.pk}",
                                    details={"task_ids": locked_ids, "task_count": len(locked_ids), "grading_mode": mode},
                                )
                    elif action in {"set_marks_selected", "set_marks_all"}:
                        raw_marks = request.POST.get("bulk_marks", "").strip()
                        try:
                            bulk_score = Decimal(raw_marks)
                            if bulk_score <= Decimal("0"):
                                bulk_score = Decimal("1")
                            owned_tasks.update(max_score=bulk_score)
                            AuditEvent.objects.create(
                                actor=request.user,
                                action="daily_tasks_bulk_marks_updated",
                                target=f"teacher:{request.user.pk}",
                                details={"task_ids": locked_ids, "task_count": len(locked_ids), "max_score": str(bulk_score)},
                            )
                        except Exception:
                            message = "Enter a valid positive number for marks."
                    elif action in {"enable_selected", "enable_all"}:
                        owned_tasks = _whole_task_members(owned_tasks, request.user)
                        owned_tasks.filter(Q(published=False) | Q(enabled_at__isnull=True)).update(enabled_at=timezone.now())
                        owned_tasks.update(published=True)
                        AuditEvent.objects.create(
                            actor=request.user,
                            action="daily_tasks_bulk_enabled",
                            target=f"teacher:{request.user.pk}",
                            details={"task_ids": locked_ids, "task_count": len(locked_ids)},
                        )
                    elif action in {"disable_selected", "disable_all"}:
                        owned_tasks = _whole_task_members(owned_tasks, request.user)
                        owned_tasks.update(published=False)
                        AuditEvent.objects.create(
                            actor=request.user,
                            action="daily_tasks_bulk_disabled",
                            target=f"teacher:{request.user.pk}",
                            details={"task_ids": locked_ids, "task_count": len(locked_ids)},
                        )
                    else:
                        AuditEvent.objects.create(
                            actor=request.user,
                            action="daily_tasks_bulk_deleted",
                            target=f"teacher:{request.user.pk}",
                            details={"task_ids": locked_ids, "task_count": len(locked_ids)},
                        )
                        owned_tasks.delete()
            if not message:
                return redirect("/portal/daily-tasks/")
        if request.method == "POST" and request.POST.get("action") in {"set_published", "review_answer", "delete_task", "configure_grading", "resolve_dispute", "configure_schedule"}:
            task_id = request.POST.get("task_id", "")
            with transaction.atomic():
                try:
                    task = Assignment.objects.select_for_update().get(
                        pk=task_id if task_id.isdigit() else None,
                        created_by=request.user,
                    )
                except Assignment.DoesNotExist:
                    task = None
                if not task:
                    message = "That daily task could not be found or is not yours to manage."
                elif request.POST.get("action") == "delete_task":
                    submission_count = task.submissions.count()
                    task_target = f"daily_task:{task.pk}"
                    AuditEvent.objects.create(
                        actor=request.user,
                        action="daily_task_deleted",
                        target=task_target,
                        details={"title": task.title, "submission_count": submission_count},
                    )
                    task.delete()
                elif request.POST.get("action") == "configure_schedule":
                    schedule_form = ScheduleForm(request.POST, prefix=f"schedule-{task.pk}")
                    if schedule_form.is_valid():
                        for field, value in schedule_form.cleaned_data.items():
                            setattr(task, field, value)
                        members = Assignment.objects.filter(assessment_id=task.assessment_id, class_section_id=task.class_section_id, lab_id=task.lab_id, created_by=request.user) if task.assessment_id else Assignment.objects.filter(pk=task.pk)
                        members.update(**schedule_form.cleaned_data)
                    else:
                        message = "Schedule not saved: " + str(schedule_form.errors.as_text())
                elif request.POST.get("action") == "set_published":
                    enabled = request.POST.get("published") == "1"
                    if enabled and (not task.published or not task.enabled_at):
                        task.enabled_at = timezone.now()
                    task.published = enabled
                    members = Assignment.objects.filter(assessment_id=task.assessment_id, class_section_id=task.class_section_id, lab_id=task.lab_id, created_by=request.user) if task.assessment_id else Assignment.objects.filter(pk=task.pk)
                    if enabled:
                        members.filter(Q(published=False) | Q(enabled_at__isnull=True)).update(enabled_at=timezone.now())
                    members.update(published=enabled)
                elif request.POST.get("action") == "configure_grading":
                    mode = request.POST.get("grading_mode", Assignment.GradingMode.MANUAL)
                    expected_sql = request.POST.get("expected_sql", "").strip()
                    raw_marks = request.POST.get("max_score", "").strip()
                    try:
                        max_score = Decimal(raw_marks) if raw_marks else task.max_score
                        if max_score <= Decimal("0"):
                            max_score = Decimal("1")
                    except Exception:
                        max_score = task.max_score
                    if mode not in Assignment.GradingMode.values:
                        message = "Choose a valid grading method."
                    elif mode != Assignment.GradingMode.MANUAL and not expected_sql:
                        message = "Enter a reference SQL statement to enable automatic evaluation."
                    elif mode == Assignment.GradingMode.RESULT_MATCH:
                        from .portal_views import _is_supported_auto_grade_query
                        if not _is_supported_auto_grade_query(expected_sql):
                            message = "Result comparison requires one supported SQL statement (SELECT, CREATE TABLE, INSERT, UPDATE, or DELETE)."
                    if not message:
                        task.grading_mode = mode
                        task.expected_sql = expected_sql if mode != Assignment.GradingMode.MANUAL else ""
                        task.max_score = max_score
                        task.allow_unexecuted_statements = request.POST.get("allow_unexecuted_statements") == "on"
                        task.save(update_fields=("grading_mode", "expected_sql", "max_score", "allow_unexecuted_statements"))
                elif request.POST.get("action") == "resolve_dispute":
                    submission_id = request.POST.get("submission_id", "")
                    submission = Submission.objects.select_for_update().filter(
                        pk=submission_id if submission_id.isdigit() else None,
                        assignment=task,
                        status=Submission.Status.DISPUTED,
                    ).first()
                    verdict = request.POST.get("verdict")
                    response = request.POST.get("dispute_response", "").strip()
                    if not submission:
                        message = "That open student dispute could not be found."
                    elif verdict not in {"uphold", "accept"}:
                        message = "Choose whether to uphold or accept the dispute."
                    elif not response:
                        message = "Enter a response for the student."
                    else:
                        from .grading_audit import record, daily_snapshot
                        before = daily_snapshot(submission)
                        submission.is_correct = verdict == "accept"
                        submission.status = Submission.Status.REVIEWED
                        submission.score = task.max_score if submission.is_correct else 0
                        submission.feedback = response
                        submission.dispute_response = response
                        submission.dispute_resolved_at = timezone.now()
                        submission.reviewed_at = timezone.now()
                        submission.save(update_fields=("is_correct", "status", "score", "feedback", "dispute_response", "dispute_resolved_at", "reviewed_at"))
                        record(request.user, f"submission:{submission.pk}", "objection_reviewed", before, daily_snapshot(submission))
                        AuditEvent.objects.create(actor=request.user, action="daily_task_dispute_resolved", target=f"submission:{submission.pk}", details={"task_id": task.pk, "verdict": verdict})
                else:
                    submission_id = request.POST.get("submission_id", "")
                    try:
                        submission = Submission.objects.select_for_update().get(
                            pk=submission_id if submission_id.isdigit() else None,
                            assignment=task,
                        )
                    except Submission.DoesNotExist:
                        submission = None
                    if submission and not submission.is_correct:
                        # A teacher must review the answer version currently stored.
                        version = submission.last_attempt_at or submission.submitted_at
                        if request.POST.get("answer_version") != version.isoformat():
                            message = "The student submitted a newer answer. Review it before marking."
                        elif request.POST.get("verdict") in {"correct", "retry", "marks"}:
                            manual_score = None
                            if request.POST.get("verdict") == "marks":
                                try:
                                    manual_score = Decimal(request.POST.get("manual_score", ""))
                                    if not manual_score.is_finite() or manual_score < 0 or manual_score > task.max_score or manual_score.as_tuple().exponent < -2:
                                        raise ValueError()
                                except Exception:
                                    from django.http import HttpResponseBadRequest
                                    return HttpResponseBadRequest(f"Enter marks from 0 to {task.max_score}, with at most two decimal places.")
                            from .grading_audit import record, daily_snapshot
                            before = daily_snapshot(submission)
                            submission.is_correct = request.POST["verdict"] == "correct"
                            submission.status = Submission.Status.REVIEWED
                            submission.score = manual_score if manual_score is not None else task.max_score if submission.is_correct else 0
                            if manual_score is not None:
                                submission.is_correct = manual_score == task.max_score
                            submission.reviewed_at = timezone.now()
                            submission.feedback = request.POST.get("feedback", "").strip()
                            submission.save(update_fields=("is_correct", "status", "score", "reviewed_at", "feedback"))
                            record(request.user, f"submission:{submission.pk}", "manual_review", before, daily_snapshot(submission))
                            from .classwork import _notify
                            _notify(submission.student, request.user, "grade_returned", f"Feedback available: {task.title}", submission.feedback, "/portal/daily-tasks/")
                            if submission.is_correct:
                                # Once a teacher confirms one answer, apply that decision to every
                                # matching answer for the same question, including prior attempts.
                                answer_key = _equivalent_answer_key(submission.answer)
                                matching = [item.pk for item in Submission.objects.filter(assignment=task)
                                            if _equivalent_answer_key(item.answer) == answer_key]
                                Submission.objects.filter(pk__in=matching).update(
                                    is_correct=True, status=Submission.Status.REVIEWED,
                                    score=task.max_score, reviewed_at=submission.reviewed_at,
                                    feedback=submission.feedback,
                                )
            if not message:
                if request.POST.get("return_view") == "review":
                    from urllib.parse import urlencode
                    filters = {key: value for key, value in request.GET.items() if key in {"review_class", "review_status", "review_date", "review_page", "review_sort", "review_dir", "review_student", "review_task", "review_result", "review_review"}}
                    return redirect("/portal/daily-tasks/?" + urlencode({"view": "review", **filters}) + "#submission-review")
                return redirect("/portal/daily-tasks/")
        form = DailyTaskForm(request.POST if request.method == "POST" and request.POST.get("action", "") in ("", "preview_import") else None, request.FILES or None)
        if request.method == "POST" and request.POST.get("action", "") in ("", "preview_import") and form.is_valid():
            stage_token, preview = stage_import(request.user, form.cleaned_data)
        tasks = Assignment.objects.filter(created_by=request.user).select_related("class_section__course", "assessment", "lab").prefetch_related("submissions__student").order_by("pk")
    else:
        # Resolve the audience from live enrollments, not a recipient snapshot:
        # students enrolled after a task was created see it too.
        tasks = available_daily_tasks_for_student(request.user).order_by("pk")
        if request.method == "POST":
            if request.POST.get("action") == "dispute_answer":
                submission_id = request.POST.get("submission_id", "")
                reason = request.POST.get("dispute_message", "").strip()
                submission = Submission.objects.filter(
                    pk=submission_id if submission_id.isdigit() else None,
                    student=request.user,
                    status=Submission.Status.AUTO_GRADED,
                    is_correct=False,
                    assignment__in=tasks,
                ).first()
                if not submission:
                    message = "This answer cannot be disputed now. It may already be under review or resolved."
                elif not reason:
                    message = "Explain why you think the automatic evaluation is incorrect."
                elif len(reason) > 4000:
                    message = "Keep the dispute explanation under 4,000 characters."
                else:
                    submission.dispute_message = reason
                    submission.disputed_at = timezone.now()
                    submission.status = Submission.Status.DISPUTED
                    submission.save(update_fields=("dispute_message", "disputed_at", "status"))
                    AuditEvent.objects.create(actor=request.user, action="daily_task_disputed", target=f"submission:{submission.pk}", details={"task_id": submission.assignment_id})
                    return redirect("/portal/daily-tasks/")
            if request.POST.get("action") == "dispute_answer":
                pass
            else:
                task_id = request.POST.get("task_id", "")
                answer = ""
                history_id = request.POST.get("history_id", "")
                if not history_id:
                    message = "Choose a successfully executed statement from SQL history before submitting."
                else:
                    history = CompilerQueryHistory.objects.filter(
                        pk=history_id if history_id.isdigit() else None, student=request.user, status="success",
                    ).first()
                    if history:
                        answer = history.sql
                    else:
                        message = "That successful statement is no longer available. Choose another statement from SQL history."
                evaluated_task = None
                submitted_answer = ""
                submitted_at = None
                with transaction.atomic():
                    try:
                        task = tasks.select_for_update().get(pk=task_id if task_id.isdigit() else None)
                    except Assignment.DoesNotExist:
                        task = None
                    if message:
                        pass
                    elif not task:
                        message = "This question is not currently enabled for you."
                    elif submission_window_error(task):
                        message = submission_window_error(task)
                    elif not answer:
                        message = "Choose a successfully executed statement from SQL history before submitting."
                    else:
                        now = timezone.now()
                        submission, created = Submission.objects.select_for_update().get_or_create(
                            assignment=task, student=request.user,
                            defaults={"answer": answer, "is_late": late_submission(task, now), "first_attempt_at": now, "last_attempt_at": now, "submitted_at": now},
                        )
                        if submission.is_correct:
                            message = "Your answer is marked correct. Further attempts are locked."
                        elif submission.status == Submission.Status.DISPUTED:
                            message = "Your answer is under dispute review. Wait for your teacher’s response before retrying."
                        elif not created:
                            submission.first_attempt_at = submission.first_attempt_at or submission.submitted_at
                            submission.last_attempt_at = now
                            submission.submitted_at = now
                            submission.answer = answer
                            submission.is_late = late_submission(task, now)
                            submission.status = Submission.Status.SUBMITTED
                            submission.reviewed_at = None
                            submission.feedback = ""
                            submission.score = None
                            submission.dispute_message = ""
                            submission.disputed_at = None
                            submission.dispute_response = ""
                            submission.dispute_resolved_at = None
                            submission.save(update_fields=("is_late", "first_attempt_at", "last_attempt_at", "submitted_at", "answer", "status", "reviewed_at", "feedback", "score", "dispute_message", "disputed_at", "dispute_response", "dispute_resolved_at"))
                        if not message:
                            evaluated_task, submitted_answer, submitted_at = task, answer, submission.last_attempt_at
                if not message and evaluated_task:
                    if evaluated_task.grading_mode != Assignment.GradingMode.MANUAL:
                        _apply_daily_auto_grade(request, evaluated_task, submission)
                    return redirect("/portal/daily-tasks/")
        selected_class = request.GET.get("class", "")
        if selected_class.isdigit():
            tasks = tasks.filter(class_section_id=int(selected_class))
        selected_task = request.GET.get("task", "")
        if selected_task.isdigit():
            tasks = tasks.filter(pk=int(selected_task))
        submissions = {item.assignment_id: item for item in Submission.objects.filter(student=request.user, assignment__in=tasks)}
        answer_drafts = {item.assignment_id: item for item in DailyTaskAnswerDraft.objects.filter(student=request.user, assignment__in=tasks)}
        tasks = list(tasks)
        for task in tasks:
            task.student_submission = submissions.get(task.pk)
            task.student_answer_draft = answer_drafts.get(task.pk)
            task.has_saved_answer = bool(task.student_answer_draft and task.student_answer_draft.answer)
            task.student_state = task.student_submission.review_state if task.student_submission else "pending"
            task.window_error = submission_window_error(task)
        groups = {}
        for task in tasks:
            key = (task.assessment_id or f"assignment:{task.pk}", task.class_section_id, task.lab_id)
            groups.setdefault(key, []).append(task)
        for group in groups.values():
            ids = [item.pk for item in group]
            for item in group:
                item.daily_group_task_ids = ids
            last = group[-1]
            last.daily_group_last = True
            last.daily_group_count = len(group)
            last.daily_group_open = any(
                not item.student_submission or
                (not item.student_submission.is_correct and item.student_submission.status != Submission.Status.DISPUTED)
                for item in group
            )
    if teacher:
        for task in tasks:
            task.schedule_form = ScheduleForm(prefix=f"schedule-{task.pk}", initial={field: getattr(task, field) for field in ("start_at", "due_at", "late_until", "late_policy", "duration_minutes")})
            for submission in task.submissions.all():
                submission.answer_version = (submission.last_attempt_at or submission.submitted_at).isoformat()
    from .test_reevaluation import start_grading_worker
    start_grading_worker()
    daily_view = request.GET.get("view", "library" if teacher else "tasks")
    daily_view = {"mappings": "tasks", "responses": "review"}.get(daily_view, daily_view)
    if daily_view not in {"library", "tasks", "create", "review", "report"}: daily_view = "library" if teacher else "tasks"
    if teacher and (preview is not None or (form and form.is_bound and request.POST.get("action", "") in {"", "preview_import", "commit_import"})):
        daily_view = "create"

    student_metrics = None
    teacher_metrics = None
    if teacher:
        total_tasks = len(tasks)
        total_subs = sum(t.submissions.count() for t in tasks)
        active_classes_count = classes.count()
        pending_reviews = sum(1 for t in tasks for s in t.submissions.all() if s.status in ['submitted', 'disputed'])
        teacher_metrics = {
            "total_tasks": total_tasks,
            "total_submissions": total_subs,
            "active_classes": active_classes_count,
            "pending_reviews": pending_reviews,
        }
    else:
        total_count = len(tasks)
        completed_count = sum(1 for t in tasks if t.student_submission and t.student_submission.is_correct)
        pending_count = sum(1 for t in tasks if not t.student_submission or (not t.student_submission.is_correct and t.student_submission.status != 'disputed'))
        earned_score = sum(float(t.student_submission.score) for t in tasks if t.student_submission and t.student_submission.score is not None)
        total_score = sum(float(t.max_score or 1.0) for t in tasks)
        student_metrics = {
            "total": total_count,
            "completed": completed_count,
            "pending": pending_count,
            "earned_score": earned_score,
            "total_score": total_score,
        }

    from .assessment_library import library_context
    return _render_dashboard("daily-tasks.html", {
        "user": request.user, "portal_role": role, "is_daily_tasks_page": True,
        "has_multiple_roles": len(_available_portal_roles(request.user)) > 1,
        "global_default_accent": _global_default_accent(), "dashboard_home_path": _dashboard_path(role),
        "dashboard_navigation_items": _dashboard_navigation_items(role),
        "tasks": tasks, "form": form, "message": message, "preview": preview, "stage_token": stage_token, "focus_task_id": request.GET.get("task", ""), "daily_view": daily_view,
        "student_metrics": student_metrics, "teacher_metrics": teacher_metrics,
        **(library_context(request, "daily") if teacher and daily_view == "library" else {}),
        **(review_context(request, classes) if teacher and daily_view in {"review", "report"} else {}),
    }, request)
