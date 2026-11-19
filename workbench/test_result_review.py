"""Teacher-owned review and student-owned question objections."""
from decimal import Decimal, InvalidOperation
from django.db import transaction
from django.http import HttpResponseBadRequest, HttpResponseForbidden
from django.shortcuts import get_object_or_404, redirect
from django.utils import timezone
from .models import PortalUser, TestAttempt, TestAnswer, SQLTestQuestion, TestReevaluationJob


def result_action(request, role):
    action = request.POST.get("action")
    if action == "apply_test_reevaluation":
        if role != PortalUser.Role.TEACHER:
            return HttpResponseForbidden("Teacher access required.")
        job = get_object_or_404(TestReevaluationJob, pk=request.POST.get("job_id"),
            requested_by=request.user, test__created_by=request.user)
        from .test_reevaluation import apply_job
        try:
            apply_job(job.pk, request.user)
        except ValueError as exc:
            request.session["test_result_error"] = str(exc)
            return redirect("/portal/tests/?view=results")
        return redirect("/portal/tests/?view=results&reevaluation_applied=1")
    if action == "update_test_reference_sql":
        if role != PortalUser.Role.TEACHER:
            return HttpResponseForbidden("Teacher access required.")
        with transaction.atomic():
            attempt = get_object_or_404(TestAttempt.objects.select_for_update().select_related("test"),
                pk=request.POST.get("attempt_id"), test__created_by=request.user, submitted_at__isnull=False)
            question = get_object_or_404(SQLTestQuestion.objects.select_for_update(),
                pk=request.POST.get("question_id"), test_id=attempt.test_id)
            source = request.POST.get("reference_sql", "").strip()
            from .assessment_sandbox import checked_statements
            try:
                if not checked_statements(source):
                    raise ValueError("Enter reference SQL before saving.")
            except ValueError as exc:
                return HttpResponseBadRequest(str(exc))
            from .grading_audit import record
            record(request.user, f"test_reference:{question.pk}", "reference_updated",
                {"sql": question.expected_sql}, {"sql": source, "attempt": attempt.pk})
            question.expected_sql = source
            question.save(update_fields=["expected_sql"])
            operation = request.POST.get("operation", "save")
            if operation in {"reference", "student", "all"}:
                from .test_reevaluation import queue_reevaluation
                try:
                    queue_reevaluation(attempt.test, request.user, attempt, question, operation)
                except ValueError as exc:
                    transaction.set_rollback(True)
                    return HttpResponseBadRequest(str(exc))
        return redirect(f"/portal/tests/?view=results&reference_updated=1#student-result-{attempt.pk}")
    if action in {"review_test_result", "publish_test_result"}:
        if role != PortalUser.Role.TEACHER:
            return HttpResponseForbidden("Teacher access required.")
        with transaction.atomic():
            attempt = get_object_or_404(TestAttempt.objects.select_for_update().select_related("test", "student"),
                pk=request.POST.get("attempt_id"), test__created_by=request.user, submitted_at__isnull=False)
            from .grading_audit import record, test_snapshot
            before = test_snapshot(attempt)
            questions = list(attempt.test.questions.order_by("position", "pk"))
            changes = []
            for question in questions:
                try:
                    score = Decimal(request.POST.get(f"score_{question.pk}", ""))
                    if not score.is_finite() or score < 0 or score > question.marks:
                        raise ValueError()
                except (InvalidOperation, ValueError):
                    return HttpResponseBadRequest(f"Question {question.position}: enter marks from 0 to {question.marks}.")
                if score.as_tuple().exponent < -2:
                    return HttpResponseBadRequest("Use at most two decimal places for marks.")
                feedback = request.POST.get(f"feedback_{question.pk}", "").strip()
                reply = request.POST.get(f"objection_reply_{question.pk}", "").strip()
                if len(feedback) > 5000 or len(reply) > 5000:
                    return HttpResponseBadRequest("Keep feedback and replies within 5,000 characters.")
                changes.append((question, score, feedback, reply))
            for question, score, feedback, reply in changes:
                answer, _ = TestAnswer.objects.get_or_create(attempt=attempt, question=question)
                answer.score, answer.is_correct, answer.feedback = score, score == question.marks, feedback
                if answer.objection and reply:
                    answer.objection_reply = reply
                    answer.objection_reviewed_at = timezone.now()
                answer.save()
            attempt.score = sum((row[1] for row in changes), Decimal("0"))
            # Saving a revised review withdraws the old publication until re-submitted.
            attempt.result_published_at = timezone.now() if action == "publish_test_result" else None
            attempt.save(update_fields=["score", "result_published_at"])
            record(request.user, f"test_attempt:{attempt.pk}", action, before, test_snapshot(attempt))
            if action == "publish_test_result":
                from .classwork import _notify
                _notify(attempt.student, request.user, "grade_returned", f"Test result: {attempt.test.title}",
                    f"Score {attempt.score} / {attempt.test.total_marks}. Review your question-wise result.", "/portal/tests/")
        return redirect("/portal/tests/?view=results")
    if action == "test_question_objection":
        if role != PortalUser.Role.STUDENT:
            return HttpResponseForbidden("Student access required.")
        text = request.POST.get("objection", "").strip()
        if not text or len(text) > 5000:
            return HttpResponseBadRequest("Enter an objection within 5,000 characters.")
        with transaction.atomic():
            answer = get_object_or_404(TestAnswer.objects.select_for_update().select_related("attempt__test"),
                pk=request.POST.get("answer_id"), attempt__student=request.user,
                attempt__submitted_at__isnull=False, attempt__result_published_at__isnull=False)
            if answer.objection and not answer.objection_reviewed_at:
                return HttpResponseBadRequest("This question already has an objection awaiting review.")
            answer.objection, answer.objection_at = text, timezone.now()
            answer.objection_reply, answer.objection_reviewed_at = "", None
            answer.save(update_fields=["objection", "objection_at", "objection_reply", "objection_reviewed_at"])
            from .classwork import _notify
            _notify(answer.attempt.test.created_by, request.user, "classwork_comment",
                f"Question objection: {answer.attempt.test.title}", text, "/portal/tests/?view=results")
        return redirect("/portal/tests/")
    return None
