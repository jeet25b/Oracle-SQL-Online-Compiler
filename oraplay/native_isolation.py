"""Apply native compiler isolation headers, including WhiteNoise responses."""


def isolated_response(start_response, path):
    """Wrap WSGI start_response without changing unrelated response headers."""
    worker = path in {'/portal/assets/native-wasm-worker.js', '/portal/assets/python-worker.js', '/portal/assets/python-notebook-worker.js'}
    page = path in {
        '/portal/compiler/C/', '/portal/compiler/CPP/', '/portal/compiler/PYTHON/',
        '/portal/compiler/c/', '/portal/compiler/cpp/',
        '/portal/compiler/console/',
    }
    if not (worker or page):
        return start_response

    required = {'Cross-Origin-Embedder-Policy': 'require-corp'}
    if worker:
        required['Cross-Origin-Resource-Policy'] = 'same-origin'
    if page:
        required['Cross-Origin-Opener-Policy'] = 'same-origin'

    def start_isolated(status, headers, exc_info=None):
        names = {name.lower() for name in required}
        headers = [(name, value) for name, value in headers if name.lower() not in names]
        headers.extend(required.items())
        if exc_info is None:
            return start_response(status, headers)
        return start_response(status, headers, exc_info)

    return start_isolated
