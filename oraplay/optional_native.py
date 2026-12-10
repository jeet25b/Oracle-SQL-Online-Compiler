"""Keep optional native compiler components from disabling the whole portal."""
import importlib
import logging
from types import SimpleNamespace
from django.http import JsonResponse

logger = logging.getLogger(__name__)


def native_component(name, attributes):
    try:
        return importlib.import_module('workbench.' + name)
    except ModuleNotFoundError as exc:
        missing = exc.name or ''
        if not (missing.startswith('workbench.native_') or missing == 'workbench.msys2_runner'):
            raise
        logger.error('Native component %s unavailable: missing %s', name, missing)

    def unavailable(request, *args, **kwargs):
        response = JsonResponse({
            'error': 'C/C++ services are temporarily unavailable because required server files are missing.',
            'ready': False,
        }, status=503)
        response['Cache-Control'] = 'no-store'
        return response

    return SimpleNamespace(**{attribute: unavailable for attribute in attributes})
