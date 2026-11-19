from decimal import Decimal
from unittest.mock import patch
from django.http import Http404
from django.test import TestCase, RequestFactory
from django.template import Template, Context
from django.template.loader import get_template
from django.utils import timezone
from .models import PortalUser, Course, ClassSection, SQLTest, SQLTestQuestion, TestAttempt, TestAnswer
from .test_result_review import result_action


class TestResultReviewTests(TestCase):
    def setUp(self):
        self.teacher = PortalUser.objects.create_user(username="review-teacher", role="TEACHER")
        self.other = PortalUser.objects.create_user(username="review-other", role="TEACHER")
        self.student = PortalUser.objects.create_user(username="review-student", role="STUDENT", first_name="Student Name")
        course = Course.objects.create(code="REV", name="Review")
        section = ClassSection.objects.create(course=course, name="A")
        self.test = SQLTest.objects.create(course=course, class_section=section, created_by=self.teacher,
            title="Review test", published=True, total_marks=4)
        self.question = SQLTestQuestion.objects.create(test=self.test, prompt="Select employees", marks=4)
        self.attempt = TestAttempt.objects.create(test=self.test, student=self.student, submitted_at=timezone.now(), status="submitted")
        self.answer = TestAnswer.objects.create(attempt=self.attempt, question=self.question, answer="SELECT * FROM employee;")

    def post(self, action, user=None, **fields):
        user = user or self.teacher
        request = RequestFactory().post("/portal/tests/", {"action": action, "attempt_id": self.attempt.pk, **fields})
        request.user = user
        return result_action(request, user.role)

    def marks(self, score="3"):
        return {f"score_{self.question.pk}": score, f"feedback_{self.question.pk}": "Reviewed feedback"}

    def test_review_is_private_until_teacher_publishes(self):
        self.assertEqual(self.post("review_test_result", **self.marks()).status_code, 302)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.score, Decimal("3"))
        self.assertIsNone(self.attempt.result_published_at)
        with patch("workbench.classwork._notify") as notify:
            self.assertEqual(self.post("publish_test_result", **self.marks()).status_code, 302)
        notify.assert_called_once()
        self.attempt.refresh_from_db()
        self.assertIsNotNone(self.attempt.result_published_at)
        self.answer.refresh_from_db()
        self.assertEqual(self.answer.feedback, "Reviewed feedback")

    def test_invalid_marks_never_change_saved_result(self):
        for score in ("-1", "5", "NaN", "Infinity", "", "1.234"):
            self.assertEqual(self.post("publish_test_result", **self.marks(score)).status_code, 400)
        self.answer.refresh_from_db()
        self.attempt.refresh_from_db()
        self.assertIsNone(self.answer.score)
        self.assertIsNone(self.attempt.result_published_at)

    def test_other_teacher_and_student_cannot_review(self):
        with self.assertRaises(Http404):
            self.post("review_test_result", user=self.other, **self.marks())
        self.assertEqual(self.post("publish_test_result", user=self.student, **self.marks()).status_code, 403)

    def test_student_can_object_only_to_own_published_answer(self):
        with self.assertRaises(Http404):
            self.post("test_question_objection", user=self.student, answer_id=self.answer.pk, objection="Check my answer")
        self.attempt.result_published_at = timezone.now()
        self.attempt.save()
        with patch("workbench.classwork._notify"):
            self.assertEqual(self.post("test_question_objection", user=self.student,
                answer_id=self.answer.pk, objection="Check my answer").status_code, 302)
        self.answer.refresh_from_db()
        self.assertEqual(self.answer.objection, "Check my answer")
        self.assertIsNone(self.answer.objection_reviewed_at)
        self.assertEqual(self.post("test_question_objection", user=self.student,
            answer_id=self.answer.pk, objection="Duplicate").status_code, 400)
        peer = PortalUser.objects.create_user(username="review-peer", role="STUDENT")
        with self.assertRaises(Http404):
            self.post("test_question_objection", user=peer, answer_id=self.answer.pk, objection="Foreign answer")

    def test_teacher_replies_and_publishes_revised_result(self):
        self.answer.objection = "Please check"
        self.answer.objection_at = timezone.now()
        self.answer.save()
        with patch("workbench.classwork._notify"):
            self.post("publish_test_result", **self.marks("4"), **{f"objection_reply_{self.question.pk}": "Accepted"})
        self.answer.refresh_from_db()
        self.attempt.refresh_from_db()
        self.assertEqual(self.answer.objection_reply, "Accepted")
        self.assertIsNotNone(self.answer.objection_reviewed_at)
        self.assertEqual(self.attempt.score, Decimal("4"))

    def test_student_page_hides_unpublished_marks_and_enables_published_objections(self):
        self.attempt.score = Decimal("3")
        self.attempt.save()
        self.answer.score = Decimal("3")
        self.answer.feedback = "Private review feedback"
        self.answer.save()
        source = get_template("portal-tests.html").template.source
        body = source.split('{% block dashboard_content %}', 1)[1].split('{% endblock %}', 1)[0]
        self.test.student_attempt = self.attempt
        context = {"portal_role": "STUDENT", "tests": [self.test]}
        html = Template(body).render(Context(context))
        self.assertIn("Awaiting teacher review", html)
        self.assertNotIn("Private review feedback", html)
        self.assertNotIn("Submit objection", html)
        self.attempt.result_published_at = timezone.now()
        html = Template(body).render(Context(context))
        self.assertIn("Private review feedback", html)
        self.assertIn("Submit objection", html)

    def test_tabular_report_keeps_zero_marks_and_links_to_student_review(self):
        from django.template.loader import render_to_string
        self.answer.score = Decimal("0")
        self.answer.save()
        self.attempt.score = Decimal("0")
        self.attempt.save()
        self.attempt.review_answers = [self.answer]
        self.attempt.result_percentage = Decimal("0.00")
        self.attempt.pending_objection_count = 0
        # Reuse the prepared attempt, as the teacher view does after prefetching.
        attempts = TestAttempt.objects.filter(pk=self.attempt.pk)
        attempts._result_cache = [self.attempt]
        self.test._prefetched_objects_cache = {"attempts": attempts}
        html = render_to_string("test-results-table.html", {"test": self.test})
        self.assertIn("Student Name", html)
        self.assertIn("Q1 / 4", html)
        self.assertIn("0.00%", html)
        self.assertIn("Awaiting teacher publication", html)
        self.assertIn(f'?view=results#student-result-{self.attempt.pk}', html)
        self.assertLess(html.index('Total /'), html.index('Q1 /'))
        self.assertIn("Review student", html)
        source = get_template("portal-tests.html").template.source
        body = source.split('{% block dashboard_content %}', 1)[1].split('{% endblock %}', 1)[0]
        context = {"portal_role": "TEACHER", "tests": [self.test], "test_view": "report"}
        report = Template(body).render(Context(context))
        self.assertIn('aria-current="page">Report', report)
        self.assertIn('class="test-results-table"', report)
        self.assertNotIn('data-student-result', report.split('<script>')[0])
        context["test_view"] = "results"
        results = Template(body).render(Context(context))
        self.assertNotIn('class="test-results-table"', results)
        self.assertIn('data-student-result', results)


    def test_teacher_updates_reference_without_changing_marks(self):
        self.answer.score = Decimal("2.5")
        self.answer.is_correct = False
        self.answer.save()
        response = self.post("update_test_reference_sql", question_id=self.question.pk,
            reference_sql="SELECT id FROM employee;")
        self.assertEqual(response.status_code, 302)
        self.assertIn(f"#student-result-{self.attempt.pk}", response.url)
        self.question.refresh_from_db()
        self.answer.refresh_from_db()
        self.assertEqual(self.question.expected_sql, "SELECT id FROM employee;")
        self.assertEqual(self.answer.score, Decimal("2.5"))
        self.assertFalse(self.answer.is_correct)

    def test_reference_update_enforces_ownership_scope_and_nonempty_sql(self):
        fields = {"question_id": self.question.pk, "reference_sql": "SELECT 1 FROM dual;"}
        self.assertEqual(self.post("update_test_reference_sql", user=self.student, **fields).status_code, 403)
        with self.assertRaises(Http404):
            self.post("update_test_reference_sql", user=self.other, **fields)
        other_test = SQLTest.objects.create(course=self.test.course, created_by=self.teacher, title="Other test")
        other_question = SQLTestQuestion.objects.create(test=other_test, prompt="Private question")
        with self.assertRaises(Http404):
            self.post("update_test_reference_sql", question_id=other_question.pk, reference_sql="SELECT 1 FROM dual;")
        self.assertEqual(self.post("update_test_reference_sql", question_id=self.question.pk, reference_sql="").status_code, 400)
        self.question.refresh_from_db()
        self.assertEqual(self.question.expected_sql, "")

    def test_incorrect_reference_is_open_and_editor_uses_independent_form(self):
        from django.template.loader import render_to_string
        self.answer.is_correct = False
        self.attempt.review_answers = [self.answer]
        html = render_to_string("test-student-result.html", {"test": self.test, "attempt": self.attempt})
        self.assertIn('class="test-reference-review" open', html)
        self.assertIn(f'form="reference-edit-{self.attempt.pk}-{self.question.pk}"', html)
        self.assertIn('value="update_test_reference_sql"', html)
        self.answer.is_correct = True
        html = render_to_string("test-student-result.html", {"test": self.test, "attempt": self.attempt})
        self.assertNotIn('class="test-reference-review" open', html)

    def test_reference_run_is_queued_and_does_not_change_marks(self):
        from .models import TestReevaluationJob
        from .test_reevaluation import run_job
        with patch("workbench.test_reevaluation.dispatch") as submit:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.post("update_test_reference_sql", question_id=self.question.pk,
                    reference_sql="SELECT id FROM employee;", operation="reference")
        self.assertEqual(response.status_code, 302)
        submit.assert_called_once()
        job = TestReevaluationJob.objects.get()
        with patch("workbench.test_reevaluation.close_old_connections"), patch("workbench.execution_grading.execute_isolated",
                return_value={"execution": {"queries": [], "output": ["reference executed"]}, "verification": {}}) as execute:
            run_job(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, "completed")
        self.assertIn("reference executed", job.results["reference_output"])
        execute.assert_called_once()
        self.answer.refresh_from_db()
        self.assertIsNone(self.answer.score)

    def test_all_student_reevaluation_stages_marks_until_explicit_apply(self):
        from .models import TestReevaluationJob
        from .test_reevaluation import run_job, apply_job
        peer = PortalUser.objects.create_user(username="reeval-peer", role="STUDENT")
        peer_attempt = TestAttempt.objects.create(test=self.test, student=peer, submitted_at=timezone.now(), score=1)
        TestAnswer.objects.create(attempt=peer_attempt, question=self.question, answer="SELECT id FROM employee;", score=1)
        self.answer.score = Decimal("1.5")
        self.answer.save()
        self.attempt.score = Decimal("1.5")
        self.attempt.result_published_at = timezone.now()
        self.attempt.save()
        self.post("update_test_reference_sql", question_id=self.question.pk,
            reference_sql="SELECT id FROM employee;", operation="all")
        job = TestReevaluationJob.objects.get()
        self.assertEqual(len(job.snapshot["attempts"]), 2)
        with patch("workbench.test_reevaluation.close_old_connections"), patch("workbench.execution_grading.grade_question",
                return_value={"score": Decimal("4"), "is_correct": True, "feedback": "Matches corrected reference"}) as grade:
            run_job(job.pk)
        self.assertEqual(grade.call_count, 2)
        self.attempt.refresh_from_db()
        self.assertEqual(self.attempt.score, Decimal("1.5"))
        self.assertIsNotNone(self.attempt.result_published_at)
        apply_job(job.pk, self.teacher)
        self.attempt.refresh_from_db()
        peer_attempt.refresh_from_db()
        self.assertEqual(self.attempt.score, Decimal("4"))
        self.assertEqual(peer_attempt.score, Decimal("4"))
        self.assertIsNone(self.attempt.result_published_at)
        with self.assertRaises(ValueError):
            apply_job(job.pk, self.teacher)

    def test_single_student_scope_and_changed_review_protection(self):
        from .models import TestReevaluationJob
        from .test_reevaluation import run_job, apply_job
        self.post("update_test_reference_sql", question_id=self.question.pk,
            reference_sql="SELECT id FROM employee;", operation="student")
        job = TestReevaluationJob.objects.get()
        self.assertEqual([a["id"] for a in job.snapshot["attempts"]], [self.attempt.pk])
        with patch("workbench.test_reevaluation.close_old_connections"), patch("workbench.execution_grading.grade_question",
                return_value={"score": Decimal("4"), "is_correct": True, "feedback": "Matches"}):
            run_job(job.pk)
        self.answer.feedback = "New manual review"
        self.answer.save()
        with self.assertRaisesMessage(ValueError, "reviewed marks changed"):
            apply_job(job.pk, self.teacher)
        self.answer.refresh_from_db()
        self.assertEqual(self.answer.feedback, "New manual review")
        self.assertIsNone(self.answer.score)

    def test_failed_reference_execution_keeps_existing_marks(self):
        from .models import TestReevaluationJob
        from .test_reevaluation import run_job
        self.post("update_test_reference_sql", question_id=self.question.pk,
            reference_sql="SELECT id FROM employee;", operation="student")
        job = TestReevaluationJob.objects.get()
        with patch("workbench.test_reevaluation.close_old_connections"), patch("workbench.execution_grading.grade_question",
                side_effect=ValueError("Reference invalid")), patch("workbench.test_reevaluation.logging.getLogger"):
            run_job(job.pk)
        job.refresh_from_db()
        self.assertEqual(job.status, "failed")
        self.assertEqual(job.results, {})
        self.answer.refresh_from_db()
        self.assertIsNone(self.answer.score)

    def test_changed_reference_is_explained_and_old_apply_button_hidden(self):
        from .models import TestReevaluationJob
        from .test_reevaluation import reference_changes
        from django.template.loader import render_to_string
        self.question.expected_sql = "SELECT id FROM employee;"
        self.question.save()
        snapshot = {"setup": self.test.sample_schema, "questions": [{"id": self.question.pk,
            "position": self.question.position, "expected_sql": "SELECT * FROM employee;",
            "verification_sql": self.question.verification_sql, "marks": str(self.question.marks)}], "attempts": []}
        job = TestReevaluationJob.objects.create(test=self.test, requested_by=self.teacher,
            scope="student", status="completed", snapshot=snapshot, results={"students": []})
        job.reference_changes = reference_changes(self.test, snapshot)
        self.assertIn("Question 1: reference SQL changed", job.reference_changes)
        self.test.reevaluation_history = [job]
        html = render_to_string("test-reevaluation-history.html", {"test": self.test})
        self.assertIn("older reference", html)
        self.assertNotIn("Apply proposed marks for review", html)
        request = RequestFactory().post("/portal/tests/", {"action": "apply_test_reevaluation", "job_id": job.pk})
        request.user = self.teacher
        request.session = {}
        response = result_action(request, self.teacher.role)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response.url, "/portal/tests/?view=results")
        self.assertIn("Question 1: reference SQL changed", request.session["test_result_error"])
        self.attempt.refresh_from_db()
        self.assertIsNone(self.attempt.score)

    def test_reference_guard_accepts_decimal_formatting_but_rejects_real_changes(self):
        from .test_reevaluation import reference_changes
        snapshot = {"setup": self.test.sample_schema, "questions": [{"id": self.question.pk,
            "position": self.question.position, "expected_sql": self.question.expected_sql,
            "verification_sql": self.question.verification_sql, "marks": "4.000"}]}
        self.assertEqual(reference_changes(self.test, snapshot), [])
        self.question.verification_sql = "SELECT 1 FROM dual;"
        self.question.save()
        self.assertIn("Question 1: verification SQL changed", reference_changes(self.test, snapshot))
