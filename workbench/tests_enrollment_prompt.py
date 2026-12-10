from unittest.mock import patch
from django.test import SimpleTestCase, RequestFactory
from .models import PortalUser
from .project_submissions import student_enrollment_prompt


class StudentEnrollmentPromptTests(SimpleTestCase):
    def request(self, method='get', data=None):
        request = getattr(RequestFactory(), method)('/portal/student/enrollment-number/', data or {})
        request.user = PortalUser(username='student-test', role=PortalUser.Role.STUDENT, profile_data={})
        request.session = {}
        return request

    def render_prompt(self, request):
        with patch('workbench.project_submissions._active_portal_role', return_value=PortalUser.Role.STUDENT), patch(
            'workbench.project_submissions._dashboard_context', side_effect=lambda request, role, **extra: {'user': request.user, **extra}
        ):
            return student_enrollment_prompt(request)

    def test_student_without_number_sees_enrollment_form(self):
        response = self.render_prompt(self.request())
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="enrollment_number"')
        self.assertContains(response, 'Save and continue')
        self.assertContains(response, 'csrfmiddlewaretoken')

    def test_invalid_submission_renders_validation_instead_of_500(self):
        response = self.render_prompt(self.request('post', {'enrollment_number': ''}))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'This field is required.')
