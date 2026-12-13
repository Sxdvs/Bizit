"""Pool external AI connections for a single ASGI application lifespan."""
from contextlib import asynccontextmanager
from contextvars import ContextVar
from http.cookiejar import CookieJar, DefaultCookiePolicy

import httpx

request_client: ContextVar[httpx.AsyncClient | None] = ContextVar('ai_http_client', default=None)


class RejectCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False


def new_client():
    return httpx.AsyncClient(cookies=CookieJar(policy=RejectCookies()))


@asynccontextmanager
async def client():
    shared = request_client.get()
    if shared is None:
        # CLI smoke scripts and workers without a request use a short-lived pool.
        async with new_client() as standalone:
            yield standalone
    else:
        yield shared
