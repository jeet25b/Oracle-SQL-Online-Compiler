"""Compiler authorization independent of execution backend availability."""
def has_access(request, language):
    from .models import CompilerOption
    from .portal_views import _active_portal_role
    if not request.user.is_authenticated or (_active_portal_role(request) not in {'STUDENT', 'TEACHER', 'ADMIN'} and not request.user.is_superuser):
        return False
    return CompilerOption.objects.filter(engine=language, is_active=True).exists()
