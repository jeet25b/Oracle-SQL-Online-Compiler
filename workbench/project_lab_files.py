import os

from django import forms
from django.db.models import Q
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.http import FileResponse, HttpResponseForbidden, HttpResponseNotFound
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from .assessment_library import teaching_classes
from .models import ClassSection, ClassworkComment, Enrollment, PortalNotification, PortalUser, ProjectLabFile


MAX_PROJECT_LAB_FILE_SIZE = 25 * 1024 * 1024
ALLOWED_PROJECT_LAB_EXTENSIONS = ("sql", "txt", "pdf", "doc", "docx", "zip")


def _file_class_scope(classes):
    """Build class visibility from PK-only subqueries to keep Oracle NCLOBs out of DISTINCT joins."""
    shared_ids = ProjectLabFile.objects.filter(shared_classes__in=classes).values("pk")
    legacy_ids = ProjectLabFile.objects.filter(shared_classes__isnull=True, class_section__in=classes).values("pk")
    return Q(pk__in=shared_ids) | Q(pk__in=legacy_ids)


class ProjectLabFileForm(forms.ModelForm):
    shared_classes = forms.ModelMultipleChoiceField(
        queryset=ClassSection.objects.none(), label="Share with classes", required=True,
        widget=forms.SelectMultiple(attrs={"data-searchable-multiple": "", "size": 8}),
    )
    file = forms.FileField(
        validators=[FileExtensionValidator(ALLOWED_PROJECT_LAB_EXTENSIONS)],
        help_text="SQL, TXT, PDF, DOC, DOCX or ZIP; maximum 25 MB.",
    )

    class Meta:
        model = ProjectLabFile
        fields = ("title", "description", "shared_classes", "file")
        widgets = {
            "title": forms.TextInput(attrs={"maxlength": 180, "placeholder": "e.g. Employee database project"}),
            "description": forms.Textarea(attrs={"rows": 3, "placeholder": "Instructions or notes for students (optional)"}),
        }

    def __init__(self, *args, teacher, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["shared_classes"].queryset = teaching_classes(teacher)

    def clean_file(self):
        uploaded = self.cleaned_data["file"]
        if uploaded.size > MAX_PROJECT_LAB_FILE_SIZE:
            raise ValidationError("The file must be 25 MB or smaller.")
        return uploaded


def _dashboard_context(request, role, **extra):
    from .portal_views import _available_portal_roles, _dashboard_path, _dashboard_navigation_items, _global_default_accent

    home_path = _dashboard_path(role)
    return {
        "user": request.user,
        "portal_role": role,
        "profile_role": request.user.get_role_display(),
        "has_multiple_roles": len(_available_portal_roles(request.user)) > 1,
        "global_default_accent": _global_default_accent(),
        "dashboard_navigation_items": _dashboard_navigation_items(role),
        "dashboard_home_path": home_path,
        "is_project_lab_files_page": True,
        **extra,
    }


@login_required(login_url="/portal/")
@require_http_methods(["GET", "POST"])
def project_lab_files(request):
    from .portal_views import _active_portal_role

    role = _active_portal_role(request) or request.user.role
    if role not in (PortalUser.Role.TEACHER, PortalUser.Role.STUDENT):
        return HttpResponseForbidden("Teacher or student access is required.")

    form = None
    notice = ""
    if role == PortalUser.Role.TEACHER:
        allowed_classes = teaching_classes(request.user)
        if request.method == "POST":
            if request.POST.get("action") == "comment":
                file_id = request.POST.get("file_id", "")
                item = get_object_or_404(ProjectLabFile.objects.filter(_file_class_scope(allowed_classes), uploaded_by=request.user), pk=file_id if file_id.isdigit() else None)
                body = request.POST.get("body", "").strip()
                if not body:
                    notice = "Write a message before posting."
                else:
                    ClassworkComment.objects.create(project_lab_file=item, author=request.user, body=body[:5000])
                    shared_class_ids = item.shared_classes.values_list("pk", flat=True)
                    students = PortalUser.objects.filter(enrollments__class_section_id__in=shared_class_ids, enrollments__active=True, is_active=True).distinct()
                    for student in students:
                        PortalNotification.objects.create(recipient=student, actor=request.user, kind="classwork_comment", title=f"Teacher comment: {item.title}"[:180], message=body[:500], target_url="/portal/project-lab-files/")
                    notice = "Comment posted."
            elif request.POST.get("action") == "delete":
                file_id = request.POST.get("file_id", "")
                if not file_id.isdigit():
                    return HttpResponseNotFound("Project/lab file not found.")
                item = get_object_or_404(ProjectLabFile.objects.filter(_file_class_scope(allowed_classes), uploaded_by=request.user), pk=int(file_id))
                item.file.delete(save=False)
                item.delete()
                return redirect("/portal/project-lab-files/?deleted=1")
            if request.POST.get("action") != "comment":
                form = ProjectLabFileForm(request.POST, request.FILES, teacher=request.user)
                if form.is_valid():
                    item = form.save(commit=False)
                    item.uploaded_by = request.user
                    classes = list(form.cleaned_data["shared_classes"])
                    item.class_section = classes[0]
                    item.save()
                    item.shared_classes.set(classes)
                    return redirect("/portal/project-lab-files/?uploaded=1")
        else:
            form = ProjectLabFileForm(teacher=request.user)
        files = ProjectLabFile.objects.filter(uploaded_by=request.user).filter(_file_class_scope(allowed_classes)).select_related("class_section", "class_section__course").prefetch_related("shared_classes__course", "comments__author")
        if request.GET.get("uploaded") == "1":
            notice = "Project/lab file shared with the class."
        elif request.GET.get("deleted") == "1":
            notice = "Project/lab file removed."
    else:
        enrolled_classes = Enrollment.objects.filter(student=request.user, active=True).values("class_section_id")
        files = ProjectLabFile.objects.filter(_file_class_scope(enrolled_classes)).select_related("class_section", "class_section__course", "uploaded_by").prefetch_related("shared_classes__course", "comments__author")
        if request.method == "POST" and request.POST.get("action") == "comment":
            file_id = request.POST.get("file_id", "")
            item = files.filter(pk=file_id).first() if file_id.isdigit() else None
            body = request.POST.get("body", "").strip()
            if not item:
                return HttpResponseForbidden("This project/lab file is not shared with your account.")
            if not body:
                notice = "Write a message before posting."
            else:
                ClassworkComment.objects.create(project_lab_file=item, author=request.user, body=body[:5000])
                PortalNotification.objects.create(recipient=item.uploaded_by, actor=request.user, kind="classwork_comment", title=f"Student comment: {item.title}"[:180], message=body[:500], target_url="/portal/project-lab-files/")
                notice = "Comment posted."

    files = files.order_by("class_section__course__name", "class_section__name", "-created_at", "-pk")
    context = _dashboard_context(request, role, project_lab_files=files, project_lab_file_form=form, notice=notice)
    return render(request, "project-lab-files.html", context)


@login_required(login_url="/portal/")
@require_http_methods(["GET"])
def project_lab_file_download(request, file_id):
    from .portal_views import _active_portal_role

    role = _active_portal_role(request) or request.user.role
    item = get_object_or_404(ProjectLabFile.objects.select_related("class_section", "uploaded_by").prefetch_related("shared_classes"), pk=file_id)
    allowed = False
    if role == PortalUser.Role.TEACHER:
        allowed = item.uploaded_by_id == request.user.pk and (item.shared_classes.filter(pk__in=teaching_classes(request.user)).exists() or teaching_classes(request.user).filter(pk=item.class_section_id).exists())
    elif role == PortalUser.Role.STUDENT:
        allowed = Enrollment.objects.filter(student=request.user, active=True).filter(Q(class_section_id__in=item.shared_classes.values("pk")) | Q(class_section_id=item.class_section_id)).exists()
    if not allowed:
        return HttpResponseForbidden("This project/lab file is not shared with your account.")
    if not item.file or not item.file.storage.exists(item.file.name):
        return HttpResponseNotFound("The project/lab file is no longer available.")

    filename = os.path.basename(item.file.name)
    extension = os.path.splitext(filename)[1].lower()
    inline = extension in {".sql", ".txt", ".pdf"} and request.GET.get("download") != "1"
    content_type = "text/plain; charset=utf-8" if extension in {".sql", ".txt"} else "application/pdf" if extension == ".pdf" else None
    response = FileResponse(item.file.open("rb"), as_attachment=not inline, filename=filename, content_type=content_type)
    response["X-Content-Type-Options"] = "nosniff"
    response["Cache-Control"] = "private, no-store"
    return response
