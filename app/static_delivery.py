"""Cache and compress public text assets without changing private responses."""
from pathlib import PurePosixPath

from starlette.middleware.gzip import GZipMiddleware
from starlette.staticfiles import StaticFiles

COMPRESSIBLE = {'.css', '.js', '.json', '.svg', '.html', '.txt'}


class PublicStaticFiles(StaticFiles):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.compressed = GZipMiddleware(super().__call__, minimum_size=1024, compresslevel=4)

    async def __call__(self, scope, receive, send):
        headers = dict(scope.get('headers', ()))
        if scope['method'] == 'GET' and b'range' not in headers and (
            PurePosixPath(scope['path']).suffix in COMPRESSIBLE
        ):
            await self.compressed(scope, receive, send)
        else:
            await super().__call__(scope, receive, send)

    def file_response(self, *args, **kwargs):
        response = super().file_response(*args, **kwargs)
        response.headers['Cache-Control'] = 'public, max-age=3600'
        return response
