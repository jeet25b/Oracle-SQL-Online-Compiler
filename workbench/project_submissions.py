import re
from pathlib import Path
from uuid import uuid4

from django import forms
from django.contrib.auth.decorators import login_required
from django.core.validators import FileExtensionValidator
from django.db import transaction
from django.http import FileResponse, Http404, HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_http_methods, require_safe

from .assessment_library import teaching_classes
from .models import ClassSection, Enrollment, PortalUser, ProjectLabSubmission
from .portal_views import _active_portal_role, _student_enrollment_number, _student_login_destination
from .project_lab_files import _dashboard_context


class SubmissionForm(forms.Form):
    enrollment_number = forms.CharField(label='Roll number / Enrollment number', max_length=32)
    class_section = forms.ModelChoiceField(label='Class', queryset=ClassSection.objects.none())
    document = forms.FileField(label='1. Supporting document', help_text='Any file format, maximum 25 MB.')
    code = forms.FileField(label='2. SQL code (.txt)', validators=[FileExtensionValidator(('txt',))],
                           widget=forms.ClearableFileInput(attrs={'accept': '.txt'}),
                           help_text='UTF-8 plain text, maximum 256 KB.')

    def __init__(self, *args, student, enrollment, **kwargs):
        super().__init__(*args, **kwargs)
        if enrollment:
            self.fields.pop('enrollment_number')
        self.fields['class_section'].queryset = ClassSection.objects.filter(pk__in=Enrollment.objects.filter(
            student=student, active=True).values('class_section_id'))

    def clean_document(self):
        document = self.cleaned_data['document']
        if document.size > 25 * 1024 * 1024:
            raise forms.ValidationError('The supporting document must be 25 MB or smaller.')
        return document

    def clean_code(self):
        code = self.cleaned_data['code']
        if code.size > 256 * 1024:
            raise forms.ValidationError('The SQL file must be 256 KB or smaller.')
        try:
            text = code.read().decode('utf-8-sig')
        except UnicodeDecodeError:
            raise forms.ValidationError('Save the SQL file as UTF-8 plain text.') from None
        finally:
            code.seek(0)
        if not text.strip() or '\x00' in text:
            raise forms.ValidationError('Upload a plain text file containing SQL code.')
        return code


def submission_scope(user, role):
    if role == PortalUser.Role.STUDENT:
        return ProjectLabSubmission.objects.filter(student=user)
    if role == PortalUser.Role.TEACHER:
        return ProjectLabSubmission.objects.filter(class_section__in=teaching_classes(user))
    return ProjectLabSubmission.objects.none()


def save_submission(student, enrollment, values):
    prefix = re.sub(r'[^A-Za-z0-9_-]', '_', enrollment)
    directory = f'{prefix}_{uuid4().hex}'
    suffix = Path(values['document'].name).suffix.lower()
    if not re.fullmatch(r'\.[a-z0-9]{1,12}', suffix):
        suffix = ''
    submission = ProjectLabSubmission(student=student, enrollment_number=enrollment,
                                      class_section=values['class_section'])
    saved = []
    try:
        for field, filename in (('document', f'{prefix}_supporting-document{suffix}'),
                                ('code', f'{prefix}_code.txt')):
            attachment = getattr(submission, field)
            attachment.save(f'{directory}/{filename}', values[field], save=False)
            saved.append(attachment)
        with transaction.atomic():
            if not (student.profile_data or {}).get('institution_enrollment_number'):
                student.profile_data = {**(student.profile_data or {}), 'institution_enrollment_number': enrollment}
                student.save(update_fields=['profile_data'])
            submission.save()
    except Exception:
        for attachment in saved:
            attachment.delete(save=False)
        raise


@login_required(login_url='/portal/')
@require_http_methods(['GET', 'POST'])
def project_submissions(request):
    role = _active_portal_role(request) or request.user.role
    if role not in (PortalUser.Role.STUDENT, PortalUser.Role.TEACHER):
        return HttpResponseForbidden()
    form = None
    enrollment = ''
    if role == PortalUser.Role.STUDENT:
        enrollment = _student_enrollment_number(request.user)
        data = (request.POST, request.FILES) if request.method == 'POST' else ()
        form = SubmissionForm(*data, student=request.user, enrollment=enrollment)
        if request.method == 'POST' and form.is_valid():
            save_submission(request.user, enrollment or form.cleaned_data['enrollment_number'], form.cleaned_data)
            return redirect('project_submissions')
    elif request.method == 'POST':
        return HttpResponseForbidden()
    submissions = submission_scope(request.user, role).select_related('student', 'class_section').order_by('-created_at', '-pk')
    context = _dashboard_context(request, role, submissions=submissions, submission_form=form,
                                 enrollment_number=enrollment, is_project_submissions_page=True)
    context['is_project_lab_files_page'] = False
    return render(request, 'project-submissions.html', context)


@login_required(login_url='/portal/')
@require_safe
def project_submission_download(request, submission_id, kind):
    role = _active_portal_role(request) or request.user.role
    submission = get_object_or_404(submission_scope(request.user, role), pk=submission_id)
    if kind not in ('document', 'code'):
        raise Http404
    attachment = getattr(submission, kind)
    try:
        response = FileResponse(attachment.open('rb'), as_attachment=True, filename=Path(attachment.name).name,
                                content_type='text/plain' if kind == 'code' else 'application/octet-stream')
    except FileNotFoundError:
        raise Http404 from None
    response['X-Content-Type-Options'] = 'nosniff'
    response['Cache-Control'] = 'private, no-store'
    return response


@login_required(login_url='/portal/')
@require_safe
def project_student_sql_uploads(request, student_id):
    role = _active_portal_role(request) or request.user.role
    if role != PortalUser.Role.TEACHER:
        return HttpResponseForbidden()
    submissions = submission_scope(request.user, role).filter(student_id=student_id).order_by('-created_at', '-pk')
    return JsonResponse({'files': [
        {'id': item.pk, 'name': Path(item.code.name).name, 'uploadedAt': item.created_at.isoformat()}
        for item in submissions.only('code', 'created_at')[:100]
    ]}, headers={'Cache-Control': 'private, no-store'})


class StudentEnrollmentForm(forms.Form):
    enrollment_number = forms.CharField(label='Roll number / Enrollment number', max_length=32,
                                        widget=forms.TextInput(attrs={'autofocus': True}))


@login_required(login_url='/portal/')
@require_http_methods(['GET', 'POST'])
def student_enrollment_prompt(request):
    role = _active_portal_role(request) or request.user.role
    if role != PortalUser.Role.STUDENT:
        return HttpResponseForbidden()
    if _student_enrollment_number(request.user):
        return redirect(_student_login_destination(request.user))
    form = StudentEnrollmentForm(request.POST if request.method == 'POST' else None)
    if request.method == 'POST' and form.is_valid():
        with transaction.atomic():
            student = PortalUser.objects.select_for_update().get(pk=request.user.pk)
            if not _student_enrollment_number(student):
                student.profile_data = {**(student.profile_data or {}),
                                        'institution_enrollment_number': form.cleaned_data['enrollment_number']}
                student.save(update_fields=['profile_data'])
        return redirect(_student_login_destination(student))
    context = _dashboard_context(request, role, enrollment_form=form)
    context['is_project_lab_files_page'] = False
    return render(request, 'student-enrollment-prompt.html', context)
