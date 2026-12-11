"""Authenticated Python workspace. Execution is isolated to a browser worker."""
from django.contrib.auth.decorators import login_required
from django.views.decorators.csrf import ensure_csrf_cookie
from django.http import HttpResponseNotAllowed, HttpResponseForbidden
from django.shortcuts import render

@login_required
@ensure_csrf_cookie
def compiler_page(request):
    if request.method not in {'GET', 'POST'} or (request.method == 'POST' and not getattr(request, '_compiler_navigation', False)):
        return HttpResponseNotAllowed(['GET'])
    from .portal_views import _active_portal_role
    role = _active_portal_role(request)
    if role not in {'STUDENT', 'TEACHER', 'ADMIN'} and not request.user.is_superuser:
        return HttpResponseForbidden('Choose a student, teacher or administrator role first.')
    response = render(request, 'python-compiler.html', {'portal_role': role, 'is_compiler_page': True})
    response['Cache-Control'] = 'no-store'
    response['Cross-Origin-Opener-Policy'] = 'same-origin'
    response['Cross-Origin-Embedder-Policy'] = 'require-corp'
    return response
