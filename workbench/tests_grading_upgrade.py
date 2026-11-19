from decimal import Decimal
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from django.test import TestCase, SimpleTestCase, RequestFactory
from django.utils import timezone
from .tests_test_result_review import TestResultReviewTests
from .models import Assignment, Submission, TestReevaluationJob, AuditEvent
from .test_reevaluation import queue_daily_submission, queue_reevaluation, run_job, recover_jobs


class GradingUpgradeTests(TestResultReviewTests):
    def outcome(self):
        return {"state": {}, "execution": {"queries": [], "output": []}, "verification": {"queries": [], "output": []}}

    def test_shared_grader_for_test_and_daily_uses_same_fixtures(self):
        from .portal_views import _grade_sql_test_answers
        from .daily_tasks import _evaluate_daily_answer
        request=RequestFactory().get("/");request.user=self.student
        self.question.expected_sql="SELECT 1 FROM dual;"
        task=Assignment(class_section=self.test.class_section,created_by=self.teacher, grading_mode="result_match",
            expected_sql=self.question.expected_sql,sample_schema="CREATE TABLE t(n NUMBER);", verification_sql="",max_score=4)
        self.test.sample_schema=task.sample_schema
        with patch("workbench.execution_grading.execute_isolated",return_value=self.outcome()) as execute:
            first=_grade_sql_test_answers(request,self.test,[self.question],{self.question.pk:"SELECT 1 FROM dual;"})[self.question.pk]
            second=_evaluate_daily_answer(request,task,"SELECT 1 FROM dual;")
        self.assertEqual(first,second)
        self.assertEqual(execute.call_count,4)
        for call in execute.call_args_list:self.assertEqual(call.args[2],task.sample_schema)

    def test_daily_job_does_not_overwrite_new_manual_review(self):
        task=Assignment.objects.create(class_section=self.test.class_section,created_by=self.teacher,
            expected_sql="SELECT 1 FROM dual;",max_score=4)
        submission=Submission.objects.create(assignment=task,student=self.student,answer="SELECT 1 FROM dual;",
            last_attempt_at=timezone.now())
        job=queue_daily_submission(task,submission,self.student)
        submission.score=Decimal("2.5");submission.reviewed_at=timezone.now();submission.status="reviewed";submission.save()
        with patch("workbench.test_reevaluation.close_old_connections"),patch("workbench.execution_grading.grade_question",
            return_value={"score":Decimal("4"),"is_correct":True,"feedback":"Matches"}),patch("workbench.test_reevaluation.logging.getLogger"):
            run_job(job.pk)
        submission.refresh_from_db();job.refresh_from_db()
        self.assertEqual(submission.score,Decimal("2.5"));self.assertEqual(job.status,"failed")

    def test_initial_test_job_writes_marks_without_publishing(self):
        self.question.expected_sql="SELECT 1 FROM dual;";self.question.save()
        job=queue_reevaluation(self.test,self.student,self.attempt,None,"submission_test")
        with patch("workbench.test_reevaluation.close_old_connections"),patch("workbench.execution_grading.grade_question",
            return_value={"score":Decimal("4"),"is_correct":True,"feedback":"Matches"}):run_job(job.pk)
        self.attempt.refresh_from_db();job.refresh_from_db()
        self.assertEqual(job.status,"completed");self.assertEqual(self.attempt.score,4)
        self.assertIsNone(self.attempt.result_published_at)
        self.assertTrue(AuditEvent.objects.filter(target=f"test_attempt:{self.attempt.pk}").exists())

    def test_expired_job_recovered_and_retry_limit_enforced(self):
        job=TestReevaluationJob.objects.create(test=self.test,requested_by=self.teacher,scope="reference",status="running",
            lease_until=timezone.now()-timedelta(seconds=1),lease_token="old")
        with patch("workbench.test_reevaluation.run_job") as run:recover_jobs()
        job.refresh_from_db();self.assertEqual(job.status,"queued");self.assertEqual(job.retries,1);run.assert_called_once_with(job.pk)
        job.status="running";job.retries=2;job.lease_until=timezone.now()-timedelta(seconds=1);job.save()
        with patch("workbench.test_reevaluation.run_job") as run:recover_jobs()
        job.refresh_from_db();self.assertEqual(job.status,"failed");run.assert_not_called()

    def test_reference_cache_reuses_only_same_fixture_reference(self):
        from .execution_grading import grade_question
        cache={}
        self.question.expected_sql="SELECT 1 FROM dual;"
        with patch("workbench.execution_grading.execute_isolated",return_value=self.outcome()) as execute:
            grade_question(self.student,self.question,"SELECT 1 FROM dual;","",reference_cache=cache)
            grade_question(self.student,self.question,"SELECT 1 FROM dual;","",reference_cache=cache)
            self.assertEqual(execute.call_count,3)
            grade_question(self.student,self.question,"SELECT 1 FROM dual;","CREATE TABLE t(n NUMBER);",reference_cache=cache)
            self.assertEqual(execute.call_count,5)

    def test_daily_automatic_grade_records_history_and_progress(self):
        task=Assignment.objects.create(class_section=self.test.class_section,created_by=self.teacher,
            expected_sql="SELECT 1 FROM dual;",max_score=4)
        submission=Submission.objects.create(assignment=task,student=self.student,answer="SELECT 1 FROM dual;",last_attempt_at=timezone.now())
        job=queue_daily_submission(task,submission,self.student)
        with patch("workbench.test_reevaluation.close_old_connections"),patch("workbench.execution_grading.grade_question",
            return_value={"score":Decimal("4"),"is_correct":True,"feedback":"Matches"}):run_job(job.pk)
        submission.refresh_from_db();job.refresh_from_db()
        self.assertEqual(submission.score,4);self.assertTrue(submission.is_correct)
        self.assertEqual(job.completed_units,1);self.assertEqual(job.total_units,1)
        self.assertTrue(AuditEvent.objects.filter(target=f"submission:{submission.pk}").exists())

    def test_result_filters_and_daily_tab_aliases(self):
        from .models import TeacherAssignment
        TeacherAssignment.objects.create(teacher=self.teacher,class_section=self.test.class_section)
        self.client.force_login(self.teacher)
        response=self.client.get("/portal/tests/",{"view":"results","result_student":"NO_SUCH_STUDENT"})
        self.assertEqual(response.status_code,200);self.assertEqual(response.context["tests"],[])
        for view,expected in (("mappings","tasks"),("responses","review"),("report","report")):
            response=self.client.get("/portal/daily-tasks/",{"view":view})
            self.assertEqual(response.status_code,200);self.assertEqual(response.context["daily_view"],expected)

    def test_late_cutoff_and_fractional_preview_validation(self):
        from .daily_task_workflow import submission_window_error, PreviewQuestionForm
        task=Assignment(due_at=timezone.now()-timedelta(hours=1),late_policy="allow")
        self.assertEqual(submission_window_error(task),"")
        task.late_until=timezone.now()-timedelta(seconds=1)
        self.assertIn("locked",submission_window_error(task))
        form=PreviewQuestionForm({"selected":"on","title":"Fraction","instructions":"Question","marks":"0.25","grading_mode":"manual"})
        self.assertTrue(form.is_valid(),form.errors)
        self.assertEqual(form.cleaned_data["marks"],Decimal("0.25"))

    def test_daily_manual_fractional_marks_are_validated_and_audited(self):
        task=Assignment.objects.create(class_section=self.test.class_section,created_by=self.teacher,expected_sql="SELECT 1 FROM dual;",max_score=4)
        submission=Submission.objects.create(assignment=task,student=self.student,answer="SELECT 1 FROM dual;",last_attempt_at=timezone.now())
        self.client.force_login(self.teacher)
        data={"action":"review_answer","task_id":task.pk,"submission_id":submission.pk,
            "answer_version":submission.last_attempt_at.isoformat(),"verdict":"marks","manual_score":"2.75"}
        response=self.client.post("/portal/daily-tasks/",data)
        self.assertIn(response.status_code,(200,302))
        submission.refresh_from_db();self.assertEqual(submission.score,Decimal("2.75"))
        self.assertTrue(AuditEvent.objects.filter(target=f"submission:{submission.pk}",action="assessment_grade_revision").exists())
        response=self.client.post("/portal/daily-tasks/",{**data,"manual_score":"4.01"})
        self.assertEqual(response.status_code,400)
        submission.refresh_from_db();self.assertEqual(submission.score,Decimal("2.75"))
