"""A failed atomic mapping retains the form without hiding unrelated DB errors."""
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import ExitStack

from django.db import DatabaseError
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase

from .assessment_library import manage_mapping


class MappingQuotaTests(SimpleTestCase):
    def mapping_request(self, error, published=False):
        request = RequestFactory().post("/portal/assessment-library/381/map/", {"class_sections": ["7"]})
        request.user = SimpleNamespace(is_authenticated=True)
        request.session = {}
        entry = SimpleNamespace(pk=381, kind="daily")
        with ExitStack() as stack:
            stack.enter_context(patch("workbench.portal_views._active_portal_role", return_value="TEACHER"))
            stack.enter_context(patch("workbench.portal_views._available_portal_roles", return_value=["TEACHER"]))
            stack.enter_context(patch("workbench.portal_views._global_default_accent", return_value="blue"))
            stack.enter_context(patch("workbench.portal_views._dashboard_navigation_items", return_value=[]))
            stack.enter_context(patch("workbench.assessment_library.get_object_or_404", return_value=entry))
            form = stack.enter_context(patch("workbench.assessment_library.MappingForm")).return_value
            form.is_valid.return_value = True
            form.cleaned_data = {"published": published}
            stack.enter_context(patch("workbench.assessment_library.create_mappings", side_effect=error))
            render = stack.enter_context(patch("workbench.portal_views._render_dashboard", return_value=HttpResponse()))
            response = manage_mapping(request, 381)
            response.mapping_session = request.session
            return response, render.call_args.args[1] if render.called else {}, form

    def test_quota_error_keeps_bound_form_and_shows_actionable_message(self):
        response, context, form = self.mapping_request(DatabaseError("ORA-01536: space quota exceeded for tablespace 'USERS'"))
        self.assertEqual(response.status_code, 200)
        self.assertIs(context["mapping_form"], form)
        self.assertIn("storage quota", context["mapping_error"])
        self.assertIn("No new mappings were saved", context["mapping_error"])

    def test_unrelated_database_errors_are_not_hidden(self):
        with self.assertRaises(DatabaseError):
            self.mapping_request(DatabaseError("ORA-00942: table does not exist"))

    def test_successful_draft_mapping_explains_student_visibility(self):
        response, _, _ = self.mapping_request(None)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("#portal-action-message"))
        self.assertIn("saved successfully", response.mapping_session["assessment_mapping_notice"])
        self.assertIn("Saved as a draft", response.mapping_session["assessment_mapping_notice"])


    def test_successful_published_mapping_confirms_student_visibility(self):
        response, _, _ = self.mapping_request(None, published=True)
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response["Location"].endswith("#portal-action-message"))
        self.assertIn("Published for eligible enrolled students", response.mapping_session["assessment_mapping_notice"])
