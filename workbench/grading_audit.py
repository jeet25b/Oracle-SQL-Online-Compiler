"""Append-only application records for grading and reference changes."""
import json
from .models import AuditEvent


def record(actor, target, event, before, after):
    AuditEvent.objects.create(actor=actor, action="assessment_grade_revision", target=target,
        details=json.loads(json.dumps({"event": event, "before": before, "after": after}, default=str)))


def test_snapshot(attempt):
    return {"score": attempt.score, "published_at": attempt.result_published_at,
        "answers": [{"question": a.question_id, "score": a.score, "correct": a.is_correct,
            "feedback": a.feedback, "objection_reply": a.objection_reply} for a in attempt.answers.all()]}


def daily_snapshot(submission):
    return {"score": submission.score, "correct": submission.is_correct, "feedback": submission.feedback,
        "status": submission.status, "answer_version": submission.last_attempt_at}
