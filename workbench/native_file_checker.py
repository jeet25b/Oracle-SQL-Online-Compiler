"""Authenticated browser-local C/C++ project checker."""
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_GET
from django.views.decorators.cache import never_cache
from django.shortcuts import render
from django.http import HttpResponseForbidden

@never_cache
@login_required(login_url='/portal/')
@require_GET
def file_checker(request,language):
    from .native_access import has_access
    from .portal_views import _active_portal_role
    from .project_lab_files import _dashboard_context
    if language not in {'C','CPP'} or not has_access(request,language):return HttpResponseForbidden('Compiler unavailable.')
    role=_active_portal_role(request)
    context=_dashboard_context(request,role,language=language,language_label='C++' if language=='CPP' else 'C')
    response=render(request,'native-file-checker.html',context)
    response['Cross-Origin-Opener-Policy']='same-origin';response['Cross-Origin-Embedder-Policy']='require-corp'
    return response

@never_cache
@login_required(login_url="/portal/")
@require_GET
def console_page(request):
    response=render(request,"native-console.html")
    response["Cross-Origin-Opener-Policy"]="same-origin"
    response["Cross-Origin-Embedder-Policy"]="require-corp"
    return response
