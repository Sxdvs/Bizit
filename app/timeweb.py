"""WSGI entry point for the HTTP-only Timeweb deployment."""
from urllib.parse import urlsplit

from a2wsgi import ASGIMiddleware
from app import config
from app.main import app
from app.services.oauth import origin

public_origin = origin()
if not config.TIMEWEB_WSGI or config.APP_ENV != 'production' or not public_origin.startswith('https://'):
    raise RuntimeError('Configure Bizit for Timeweb with a public HTTPS origin before installing WSGI.')
host = urlsplit(public_origin).netloc.casefold()
adapted = ASGIMiddleware(app)


def application(environ, start_response):
    if environ.get('HTTP_HOST', '').casefold() != host:
        start_response('400 Bad Request', [('Content-Type', 'text/plain; charset=utf-8')])
        return [b'Unexpected host']
    # Apache exposes index.wsgi as SCRIPT_NAME. Timeweb terminates TLS before
    # forwarding to Apache; public URLs and origin checks use the configured site.
    request = {**environ, 'SCRIPT_NAME': '', 'wsgi.url_scheme': 'https'}
    return adapted(request, start_response)
