"""Isolated reference runs and staged, teacher-requested re-evaluation."""
import json
import logging
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from types import SimpleNamespace
from django.db import close_old_connections, transaction
from django.utils import timezone
from .models import SQLTest, TestAnswer, TestAttempt, TestReevaluationJob, Submission, AuditEvent

_executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="test-reevaluation")


def queue_reevaluation(test, teacher, attempt, question, scope):
    from .execution_grading import validate_reference
    questions = list(test.questions.order_by("position", "pk"))
    if scope == "reference":
        questions = [question]
    if scope != "submission_test":
        for item in questions:
            validate_reference(item.expected_sql, item.verification_sql, test.sample_schema)
    attempts = TestAttempt.objects.filter(test=test, submitted_at__isnull=False)
    if scope in {"student", "submission_test"}:
        attempts = attempts.filter(pk=attempt.pk)
    if scope == "reference":
        attempts = attempts.none()
    snapshot = {"setup": test.sample_schema, "questions": [dict(id=q.pk, position=q.position,
        expected_sql=q.expected_sql, verification_sql=q.verification_sql, marks=str(q.marks)) for q in questions], "attempts": []}
    for entry in attempts.prefetch_related("answers"):
        answers = {str(a.question_id): {"sql": a.answer, "score": str(a.score) if a.score is not None else None,
            "feedback": a.feedback, "is_correct": a.is_correct} for a in entry.answers.all()}
        snapshot["attempts"].append({"id": entry.pk, "answers": answers})
    if scope != "reference" and not snapshot["attempts"]:
        raise ValueError("There are no submitted students to re-evaluate.")
    job = TestReevaluationJob.objects.create(test=test, requested_by=teacher, scope=scope, snapshot=snapshot, total_units=max(1, len(questions) * len(snapshot["attempts"])))
    transaction.on_commit(lambda: dispatch(job.pk))
    return job


def run_job(job_id):
    close_old_connections()
    try:
        from datetime import timedelta
        from uuid import uuid4
        token = uuid4().hex
        if not TestReevaluationJob.objects.filter(pk=job_id, status="queued").update(
                status="running", lease_token=token, lease_until=timezone.now()+timedelta(minutes=10), completed_units=0):
            return
        job = TestReevaluationJob.objects.select_related("requested_by").get(pk=job_id)
        def heartbeat(completed):
            if not TestReevaluationJob.objects.filter(pk=job_id, lease_token=token).update(
                    completed_units=completed, lease_until=timezone.now()+timedelta(minutes=10)):
                raise ValueError("The grading lease was replaced; this worker stopped.")
        from .execution_grading import execute_isolated, grade_question, validate_reference
        results = {"students": []}
        if job.scope == "reference":
            question = job.snapshot["questions"][0]
            output = execute_isolated(job.requested_by, question["expected_sql"],
                job.snapshot["setup"], question["verification_sql"])
            results["reference_output"] = "\n".join(output["execution"].get("output", []) + output["verification"].get("output", [])) or "Reference SQL executed successfully in an isolated sandbox."
            results["reference_tables"] = []
            for phase in ("execution", "verification"):
                for index, (columns, rows, ordered) in enumerate(output[phase].get("queries", [])):
                    values = [["NULL" if cell[0] == "null" else cell[1] for cell in json.loads(row)] for row in rows]
                    results["reference_tables"].append({"label": f"{phase.capitalize()} query {index + 1}",
                        "columns": [f"Column {number + 1}" for number in range(columns)], "rows": values, "count": len(values)})
        else:
            # Preflight every reference before assigning any proposed marks.
            for question in job.snapshot["questions"]:
                validate_reference(question["expected_sql"], question["verification_sql"], job.snapshot["setup"])
            reference_cache = {}
            completed = 0
            for entry in job.snapshot["attempts"]:
                grades = []
                for question in job.snapshot["questions"]:
                    candidate = entry["answers"].get(str(question["id"]), {}).get("sql", "")
                    q = SimpleNamespace(**{**question, "marks": Decimal(question["marks"])})
                    grade = grade_question(job.requested_by, q, candidate, job.snapshot["setup"], reference_cache=reference_cache)
                    completed += 1
                    heartbeat(completed)
                    grades.append({"question_id": question["id"], "position": question["position"],
                        "score": str(grade["score"]), "is_correct": grade["is_correct"], "feedback": grade["feedback"]})
                results["students"].append({"attempt_id": entry["id"], "grades": grades,
                    "total": str(sum((Decimal(g["score"]) for g in grades), Decimal("0")))})
        if job.scope in {"submission_test", "submission_daily"}:
            apply_automatic(job, results, token)
        TestReevaluationJob.objects.filter(pk=job_id, lease_token=token).update(status="completed", results=results,
            finished_at=timezone.now(), completed_units=job.total_units, lease_until=None)
    except Exception as exc:
        logging.getLogger(__name__).exception("Test re-evaluation job %s failed", job_id)
        TestReevaluationJob.objects.filter(pk=job_id, lease_token=locals().get("token", "")).update(status="failed", error=str(exc)[:2000], finished_at=timezone.now(), lease_until=None)
    finally:
        close_old_connections()


def reference_changes(test, snapshot):
    changes = []
    if test.sample_schema != snapshot.get("setup", ""):
        changes.append("Sample table setup changed")
    saved = {row["id"]: row for row in snapshot.get("questions", [])}
    questions = list(test.questions.all())
    if set(saved) != {q.pk for q in questions}:
        changes.append("The test question list changed")
    for q in questions:
        old = saved.get(q.pk)
        if not old:
            continue
        for field, value, label in (("expected_sql", q.expected_sql, "reference SQL"),
                ("verification_sql", q.verification_sql, "verification SQL"), ("position", q.position, "position")):
            if old.get(field) != value:
                changes.append(f"Question {q.position}: {label} changed")
        if Decimal(old["marks"]) != q.marks:
            changes.append(f"Question {q.position}: maximum marks changed")
    return changes


def apply_job(job_id, teacher):
    with transaction.atomic():
        job = TestReevaluationJob.objects.select_for_update().get(pk=job_id, requested_by=teacher, test__created_by=teacher)
        if job.status != "completed" or job.scope == "reference" or job.applied_at:
            raise ValueError("This re-evaluation cannot be applied.")
        test = SQLTest.objects.select_for_update().get(pk=job.test_id)
        current_questions = list(test.questions.order_by("position", "pk"))
        expected = [{"id": q.pk, "position": q.position, "expected_sql": q.expected_sql,
            "verification_sql": q.verification_sql, "marks": str(q.marks)} for q in current_questions]
        changes = reference_changes(test, job.snapshot)
        if changes:
            raise ValueError("; ".join(changes) + ". Use Save & re-evaluate in the student's Reference SQL section before applying marks.")
        for original in job.snapshot["attempts"]:
            attempt = TestAttempt.objects.select_for_update().get(pk=original["id"], test=test)
            answers = {str(a.question_id): {"sql": a.answer, "score": str(a.score) if a.score is not None else None,
                "feedback": a.feedback, "is_correct": a.is_correct} for a in attempt.answers.all()}
            if answers != original["answers"]:
                raise ValueError("Student answers or reviewed marks changed. Re-evaluate again.")
        for result in job.results["students"]:
            attempt = TestAttempt.objects.get(pk=result["attempt_id"], test=test)
            from .grading_audit import record, test_snapshot
            before = test_snapshot(attempt)
            for grade in result["grades"]:
                TestAnswer.objects.update_or_create(attempt=attempt, question_id=grade["question_id"],
                    defaults={"score": Decimal(grade["score"]), "is_correct": grade["is_correct"], "feedback": grade["feedback"]})
            attempt.score = Decimal(result["total"])
            attempt.result_published_at = None
            attempt.save(update_fields=["score", "result_published_at"])
            record(teacher, f"test_attempt:{attempt.pk}", "reevaluation_applied", before, test_snapshot(attempt))
        job.applied_at = timezone.now()
        job.save(update_fields=["applied_at"])
    return job


def queue_daily_submission(task, submission, user):
    snapshot = {"setup": task.sample_schema, "questions": [{"id": task.pk, "position": 1,
        "expected_sql": task.expected_sql, "verification_sql": task.verification_sql, "marks": str(Decimal(task.max_score).quantize(Decimal("0.01")))}],
        "attempts": [{"id": submission.pk, "answers": {str(task.pk): {"sql": submission.answer}}}],
        "answer_version": submission.last_attempt_at.isoformat() if submission.last_attempt_at else None}
    job = TestReevaluationJob.objects.create(submission=submission, requested_by=user, scope="submission_daily",
        snapshot=snapshot, total_units=1)
    transaction.on_commit(lambda: dispatch(job.pk))
    return job


def apply_automatic(job, results, token):
    """Never replace a newer answer, teacher review or published result."""
    with transaction.atomic():
        try:
            TestReevaluationJob.objects.select_for_update().get(pk=job.pk, lease_token=token)
        except TestReevaluationJob.DoesNotExist:
            raise ValueError("Grading lease expired.")
        if job.scope == "submission_daily":
            submission = Submission.objects.select_for_update().select_related("assignment").get(pk=job.submission_id)
            task = submission.assignment
            q = job.snapshot["questions"][0]
            if (submission.student_id != job.requested_by_id or submission.answer != job.snapshot["attempts"][0]["answers"][str(task.pk)]["sql"]
                    or (submission.last_attempt_at.isoformat() if submission.last_attempt_at else None) != job.snapshot["answer_version"]
                    or submission.reviewed_at or submission.status != Submission.Status.SUBMITTED
                    or task.expected_sql != q["expected_sql"] or task.verification_sql != q["verification_sql"]
                    or str(task.max_score) != q["marks"] or task.sample_schema != job.snapshot["setup"]):
                raise ValueError("Answer, reference or teacher review changed; current marks were preserved.")
            grade = results["students"][0]["grades"][0]
            before = {"score": str(submission.score), "feedback": submission.feedback}
            submission.score, submission.is_correct = Decimal(grade["score"]), grade["is_correct"]
            submission.feedback, submission.reviewed_at = grade["feedback"], timezone.now()
            submission.status = Submission.Status.AUTO_GRADED
            submission.save(update_fields=["score", "is_correct", "feedback", "reviewed_at", "status"])
            AuditEvent.objects.create(actor=job.requested_by, action="assessment_grade_revision", target=f"submission:{submission.pk}",
                details={"event": "automatic", "before": before, "after": grade, "reference": q, "job": job.pk})
        else:
            test = SQLTest.objects.select_for_update().get(pk=job.test_id)
            current = [{"id": q.pk, "position": q.position, "expected_sql": q.expected_sql,
                "verification_sql": q.verification_sql, "marks": str(q.marks)} for q in test.questions.order_by("position", "pk")]
            if current != job.snapshot["questions"] or test.sample_schema != job.snapshot["setup"]:
                raise ValueError("Reference changed; re-evaluate using the current reference.")
            for result, original in zip(results["students"], job.snapshot["attempts"]):
                attempt = TestAttempt.objects.select_for_update().get(pk=result["attempt_id"], student=job.requested_by, test=test)
                answers = {str(a.question_id): {"sql": a.answer, "score": str(a.score) if a.score is not None else None,
                    "feedback": a.feedback, "is_correct": a.is_correct} for a in attempt.answers.all()}
                if answers != original["answers"] or attempt.result_published_at:
                    raise ValueError("Answers or teacher review changed; current marks were preserved.")
                for grade in result["grades"]:
                    TestAnswer.objects.filter(attempt=attempt, question_id=grade["question_id"]).update(
                        score=Decimal(grade["score"]), is_correct=grade["is_correct"], feedback=grade["feedback"])
                before = {"score": str(attempt.score)}
                attempt.score = Decimal(result["total"])
                attempt.save(update_fields=["score"])
                AuditEvent.objects.create(actor=job.requested_by, action="assessment_grade_revision", target=f"test_attempt:{attempt.pk}",
                    details={"event": "automatic", "before": before, "after": result, "references": current, "job": job.pk})


def recover_jobs():
    """Database leases make recovery safe across server restarts and workers."""
    from django.db.models import Q, F
    from datetime import timedelta
    now = timezone.now()
    expired = TestReevaluationJob.objects.filter(status="running").filter(
        Q(lease_until__lt=now) | Q(lease_until__isnull=True, created_at__lt=now-timedelta(minutes=10)))
    expired.filter(retries__gte=2).update(status="failed", error="Grading interrupted repeatedly. Start a new evaluation.", finished_at=now)
    expired.filter(retries__lt=2).update(status="queued", retries=F("retries")+1, lease_token="", lease_until=None)
    for job_id in TestReevaluationJob.objects.filter(status="queued").order_by("pk").values_list("pk", flat=True)[:1]:
        run_job(job_id)


_worker_lock = __import__("threading").Lock()
_worker_started = False

def start_grading_worker():
    from django.conf import settings
    import threading
    if not getattr(settings, "ASSESSMENT_WORKER_AUTOSTART", True):
        return
    global _worker_started
    with _worker_lock:
        if _worker_started:
            return
        _worker_started = True
        def loop():
            import time
            while True:
                close_old_connections()
                try:
                    recover_jobs()
                except Exception:
                    logging.getLogger(__name__).exception("Grading recovery scan failed")
                finally:
                    close_old_connections()
                time.sleep(5)
        threading.Thread(target=loop, daemon=True, name="grading-recovery").start()


def dispatch(job_id):
    from django.conf import settings
    if getattr(settings, "ASSESSMENT_WORKER_AUTOSTART", True):
        _executor.submit(run_job, job_id)
