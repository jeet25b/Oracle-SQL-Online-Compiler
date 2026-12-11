import json
from importlib import import_module
from types import SimpleNamespace
from unittest.mock import patch

from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from .c_practice import c_practice_exercise, submit_c_practice


class CPracticeSubmissionTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.user = SimpleNamespace(pk=51, is_authenticated=True)
        self.exercise = SimpleNamespace(
            slug="for-loop-counting",
            locked_prefix="#include <stdio.h>\nint main(void) {\n",
            starter_code="    /* finish the loop */\n",
            locked_suffix="    return 0;\n}\n",
            hidden_test_cases=[
                {"stdin": "1\n", "stdout": "1\n"},
                {"stdin": "3\n", "stdout": "1\n2\n3\n"},
            ],
        )

    def post(self, payload):
        request = self.factory.post(
            "/api/portal/c-practice/submit",
            data=json.dumps(payload),
            content_type="application/json",
            HTTP_SEC_FETCH_SITE="same-origin",
        )
        request.user = self.user
        return request

    def grade_patches(self, results):
        return (
            patch("workbench.c_practice.get_object_or_404", return_value=self.exercise),
            patch("workbench.c_practice.has_access", return_value=True),
            patch("workbench.c_practice.runner_status", return_value={"ready": True, "message": "ready"}),
            patch("workbench.c_practice.acquire_user_slot", return_value=None),
            patch("workbench.c_practice.release_user_slot"),
            patch("workbench.c_practice.run_sandbox", side_effect=results),
        )

    def test_grading_assembles_only_server_owned_scaffold_and_hides_expected_output(self):
        results = [
            {"status": "success", "stdout": "1\n", "stderr": ""},
            {"status": "success", "stdout": "1\n2\n3\n", "stderr": ""},
        ]
        patches = self.grade_patches(results)
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5] as run:
            response = submit_c_practice(self.post({
                "slug": self.exercise.slug,
                "editableCode": "    printf(\"student code\\n\");\n",
                "prefix": "attacker supplied prefix",
                "suffix": "attacker supplied suffix",
                "hidden_test_cases": [{"stdout": "attacker supplied expectation"}],
            }))

        payload = json.loads(response.content)
        expected_source = (
            self.exercise.locked_prefix
            + "    printf(\"student code\\n\");\n"
            + self.exercise.locked_suffix
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload["passed"])
        self.assertEqual((payload["passedCases"], payload["totalCases"]), (2, 2))
        self.assertEqual([call.args for call in run.call_args_list], [
            ("C", expected_source, "1\n"),
            ("C", expected_source, "3\n"),
        ])
        self.assertNotIn("stdout", payload)
        self.assertNotIn("hidden_test_cases", payload)
        self.assertNotIn("expected", payload)

    def test_runtime_mismatch_runs_each_private_case_and_returns_only_progress(self):
        patches = self.grade_patches([
            {"status": "success", "stdout": "wrong\n", "stderr": ""},
            {"status": "runtime_error", "stdout": "", "stderr": "private runtime output"},
        ])
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5] as run:
            response = submit_c_practice(self.post({
                "slug": self.exercise.slug,
                "editableCode": "    return 0;\n",
            }))

        payload = json.loads(response.content)
        self.assertFalse(payload["passed"])
        self.assertEqual((payload["passedCases"], payload["totalCases"]), (0, 2))
        self.assertEqual(run.call_count, 2)
        self.assertNotIn("private runtime output", response.content.decode())

    def test_invalid_source_is_rejected_before_runner_access(self):
        with patch("workbench.c_practice.get_object_or_404", return_value=self.exercise), \
             patch("workbench.c_practice.has_access") as access, \
             patch("workbench.c_practice.run_sandbox") as run:
            response = submit_c_practice(self.post({
                "slug": self.exercise.slug,
                "editableCode": "\x00",
            }))

        self.assertEqual(response.status_code, 400)
        access.assert_not_called()
        run.assert_not_called()

    def test_runner_unavailable_does_not_invoke_compiler(self):
        with patch("workbench.c_practice.get_object_or_404", return_value=self.exercise), \
             patch("workbench.c_practice.has_access", return_value=True), \
             patch("workbench.c_practice.runner_status", return_value={"ready": False, "message": "Docker unavailable"}), \
             patch("workbench.c_practice.run_sandbox") as run:
            response = submit_c_practice(self.post({
                "slug": self.exercise.slug,
                "editableCode": "    return 0;\n",
            }))

        self.assertEqual(response.status_code, 503)
        run.assert_not_called()

    def test_compile_error_reports_diagnostics_without_revealing_tests(self):
        patches = self.grade_patches([
            {"status": "compile_error", "stdout": "", "stderr": "syntax error"},
        ])
        with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5] as run:
            response = submit_c_practice(self.post({
                "slug": self.exercise.slug,
                "editableCode": "broken code",
            }))

        payload = json.loads(response.content)
        self.assertFalse(payload["passed"])
        self.assertEqual(payload["diagnostics"], "syntax error")
        self.assertEqual(payload["totalCases"], 2)
        self.assertEqual(run.call_count, 1)

    def test_exercise_page_passes_only_public_editor_scaffold_to_the_template(self):
        self.exercise.hints = ["Keep iterating"]
        self.exercise.topic = "For loops"
        self.exercise.difficulty = "BEGINNER"
        self.exercise.exercise_type = "CODE"
        self.exercise.description = "Print values"
        self.exercise.recall_topic = "Variables"
        self.exercise.previous_topic_recall_code = "int count = 1;"
        self.exercise.title = "Count"
        self.exercise.hidden_test_cases = [{"stdin": "secret", "stdout": "private"}]
        request = self.factory.get("/portal/c-practice/for-loop-counting/")
        request.user = self.user
        with patch("workbench.c_practice.has_access", return_value=True), \
             patch("workbench.c_practice.get_object_or_404", return_value=self.exercise), \
             patch("workbench.c_practice._dashboard_context", return_value={}), \
             patch("workbench.c_practice.render", return_value=HttpResponse("ok")) as render:
            response = c_practice_exercise(request, self.exercise.slug)

        context = render.call_args.args[2]
        self.assertEqual(response.status_code, 200)
        self.assertEqual(context["exercise_config"], {
            "slug": self.exercise.slug,
            "prefix": self.exercise.locked_prefix,
            "starterCode": self.exercise.starter_code,
            "suffix": self.exercise.locked_suffix,
        })
        self.assertNotIn("hidden_test_cases", context["exercise_config"])
        self.assertNotIn("private", json.dumps(context["exercise_config"]))


class CPracticeRouteTests(SimpleTestCase):
    def test_seed_catalog_has_three_loop_lessons_and_a_bug_hunt(self):
        exercises = import_module("workbench.migrations.0078_c_practice_exercise").EXERCISES

        self.assertGreaterEqual(sum(item["exercise_type"] == "CODE" for item in exercises), 3)
        self.assertTrue(any(item["exercise_type"] == "BUG_HUNT" for item in exercises))
        for exercise in exercises:
            with self.subTest(slug=exercise["slug"]):
                self.assertTrue(exercise["locked_prefix"])
                self.assertTrue(exercise["starter_code"])
                self.assertTrue(exercise["locked_suffix"])
                self.assertTrue(exercise["topic"])
                self.assertTrue(exercise["difficulty"])
                self.assertTrue(exercise["recall_topic"])
                self.assertTrue(exercise["previous_topic_recall_code"])
                self.assertTrue(exercise["hints"])
                self.assertTrue(exercise["hidden_test_cases"])

    def test_c_practice_urls_are_registered(self):
        from django.urls import resolve, reverse

        self.assertEqual(reverse("c_practice_index"), "/portal/c-practice/")
        self.assertEqual(reverse("c_practice_exercise", args=["for-loop-counting"]), "/portal/c-practice/for-loop-counting/")
        self.assertEqual(resolve("/api/portal/c-practice/submit").url_name, "submit_c_practice")
