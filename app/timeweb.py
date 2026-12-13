"""WSGI entry point for the HTTP-only Timeweb deployment."""
import asyncio
import atexit
from contextlib import suppress
from urllib.parse import urlsplit

from a2wsgi import ASGIMiddleware
from app import config
from app.main import app
from app.services import ai_http, settlements
from app.services.oauth import origin

public_origin = origin()
if not config.TIMEWEB_WSGI or config.APP_ENV != 'production' or not public_origin.startswith('https://'):
    raise RuntimeError('Configure Bizit for Timeweb with a public HTTPS origin before installing WSGI.')
if config.BIZIT_LOCAL_DEMO or settlements.demo_database():
    raise RuntimeError('Synthetic hackathon database is prohibited on Timeweb.')
host = urlsplit(public_origin).netloc.casefold()
class TimewebRequests:
    """Attach one pool to the loop that the WSGI bridge uses for all requests."""

    def __init__(self):
        self.client = None
        self.loop = None

    async def __call__(self, scope, receive, send):
        if self.client is None:
            self.loop = asyncio.get_running_loop()
            self.client = ai_http.new_client()
        scope.setdefault('state', {})['ai_http'] = self.client
        await app(scope, receive, send)

    def close(self):
        if self.loop is not None and self.loop.is_running():
            with suppress(RuntimeError, TimeoutError):
                asyncio.run_coroutine_threadsafe(self.client.aclose(), self.loop).result(timeout=2)


requests = TimewebRequests()
atexit.register(requests.close)
adapted = ASGIMiddleware(requests)


def application(environ, start_response):
    if environ.get('HTTP_HOST', '').casefold() != host:
        start_response('400 Bad Request', [('Content-Type', 'text/plain; charset=utf-8')])
        return [b'Unexpected host']
    # Apache exposes index.wsgi as SCRIPT_NAME. Timeweb terminates TLS before
    # forwarding to Apache; public URLs and origin checks use the configured site.
    request = {**environ, 'SCRIPT_NAME': '', 'wsgi.url_scheme': 'https'}
    return adapted(request, start_response)
