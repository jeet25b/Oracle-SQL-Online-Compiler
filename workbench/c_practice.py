import json
import subprocess

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, render
from django.views.decorators.csrf import ensure_csrf_cookie
from django.views.decorators.http import require_GET, require_POST

from .models import CPracticeExercise
from .native_compiler import (
    SOURCE_LIMIT, acquire_user_slot, has_access, release_user_slot,
    runner_status, run_sandbox,
)


def _dashboard_context(request):
    from .portal_views import (
        _active_portal_role, _available_portal_roles, _dashboard_navigation_items,
        _global_default_accent,
    )

    role = _active_portal_role(request)
    return {
        "portal_role": role,
        "user": request.user,
        "has_multiple_roles": len(_available_portal_roles(request.user)) > 1,
        "dashboard_navigation_items": _dashboard_navigation_items(role),
        "global_default_accent": _global_default_accent(),
        "dashboard_home_path": "/teacher" if role == "TEACHER" else "/portal/student/" if role == "STUDENT" else "/admin/",
        "is_compiler_page": True,
    }


@login_required(login_url="/portal/")
@ensure_csrf_cookie
@require_GET
def c_practice_index(request):
    if not has_access(request, "C"):
        return JsonResponse({"error": "C practice is not available to your account."}, status=403)
    context = _dashboard_context(request)
    context["exercises"] = CPracticeExercise.objects.filter(is_active=True)
    return render(request, "c-practice.html", context)


@login_required(login_url="/portal/")
@ensure_csrf_cookie
@require_GET
def c_practice_exercise(request, slug):
    if not has_access(request, "C"):
        return JsonResponse({"error": "C practice is not available to your account."}, status=403)
    exercise = get_object_or_404(CPracticeExercise, slug=slug, is_active=True)
    context = _dashboard_context(request)
    context.update({
        "exercise": exercise,
        "exercise_config": {
            "slug": exercise.slug,
            "prefix": exercise.locked_prefix,
            "starterCode": exercise.starter_code,
            "suffix": exercise.locked_suffix,
        },
    })
    return render(request, "c-practice-exercise.html", context)


def _normalized_output(value):
    return value.replace("\r\n", "\n").rstrip()


@login_required(login_url="/portal/")
@require_POST
def submit_c_practice(request):
    from .views import same_origin

    if not same_origin(request):
        return JsonResponse({"error": "Cross-origin request blocked."}, status=403)
    if len(request.body) > 128 * 1024:
        return JsonResponse({"error": "Request is too large."}, status=413)
    try:
        data = json.loads(request.body)
    except (ValueError, UnicodeDecodeError):
        return JsonResponse({"error": "Send a valid JSON object."}, status=400)
    if not isinstance(data, dict):
        return JsonResponse({"error": "Send a valid JSON object."}, status=400)
    slug, editable_code = data.get("slug"), data.get("editableCode")
    if not isinstance(slug, str) or not isinstance(editable_code, str):
        return JsonResponse({"error": "Choose an exercise and enter code in its editable area."}, status=400)

    exercise = get_object_or_404(CPracticeExercise, slug=slug, is_active=True)
    source = exercise.locked_prefix + editable_code + exercise.locked_suffix
    try:
        source_size = len(source.encode("utf-8"))
    except UnicodeEncodeError:
        return JsonResponse({"error": "Source code must contain valid UTF-8 text."}, status=400)
    if source_size > SOURCE_LIMIT or "\x00" in source:
        return JsonResponse({"error": "Assembled source must be 64 KB or smaller and cannot contain NUL characters."}, status=400)
    if not has_access(request, "C"):
        return JsonResponse({"error": "C practice is not available to your account."}, status=403)
    runner = runner_status()
    if not runner["ready"]:
        return JsonResponse({"error": runner["message"]}, status=503)
    cases = exercise.hidden_test_cases
    if not isinstance(cases, list) or not cases or any(
        not isinstance(case, dict)
        or not isinstance(case.get("stdin"), str)
        or not isinstance(case.get("stdout"), str)
        for case in cases
    ):
        return JsonResponse({"error": "This exercise is not ready for grading."}, status=503)
    slot_error = acquire_user_slot(request.user.pk)
    if slot_error:
        return JsonResponse({"error": slot_error}, status=429)

    passed_cases = 0
    try:
        for case in cases:
            result = run_sandbox("C", source, case["stdin"])
            if result["status"] == "compile_error":
                return JsonResponse({
                    "passed": False,
                    "passedCases": 0,
                    "totalCases": len(cases),
                    "feedback": "Compilation failed. Check the compiler diagnostics and try again.",
                    "diagnostics": result["stderr"],
                })
            if result["status"] == "success" and _normalized_output(result["stdout"]) == _normalized_output(case["stdout"]):
                passed_cases += 1
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return JsonResponse({"error": "The local compiler sandbox could not finish. Check Docker and try again."}, status=503)
    finally:
        release_user_slot(request.user.pk)

    passed = passed_cases == len(cases)
    return JsonResponse({
        "passed": passed,
        "passedCases": passed_cases,
        "totalCases": len(cases),
        "feedback": "All hidden tests passed." if passed else "Some checks did not pass yet. Review your loop and try again.",
    })
