"""Bound concurrent attachment jobs while keeping existing HTTP response contracts."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import BoundedSemaphore

from fastapi import HTTPException


class FileQueue:
    def __init__(self, workers=2, waiting=4):
        self.slots = BoundedSemaphore(workers + waiting)
        self.executor = ThreadPoolExecutor(max_workers=workers, thread_name_prefix='bizit-file')

    async def run(self, function, *args):
        if not self.slots.acquire(blocking=False):
            raise HTTPException(503, 'Обработка файлов занята. Повторите попытку.',
                                headers={'Retry-After': '2'})
        try:
            job = self.executor.submit(function, *args)
        except RuntimeError as error:
            self.slots.release()
            raise HTTPException(503, 'Обработка файлов временно недоступна.',
                                headers={'Retry-After': '2'}) from error
        job.add_done_callback(lambda _: self.slots.release())
        return await asyncio.wrap_future(job)

    async def close(self):
        await asyncio.to_thread(self.executor.shutdown, cancel_futures=True)


# The Timeweb WSGI bridge has no ASGI startup or shutdown events. Threads start on demand.
wsgi_file_queue = FileQueue()


def for_request(request):
    return getattr(request.state, 'file_queue', None) or wsgi_file_queue
