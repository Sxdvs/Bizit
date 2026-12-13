"""Optional ASGI notifications. Message contents always use the authenticated HTTP API."""
import asyncio
from collections import defaultdict
from contextlib import suppress
from importlib.util import find_spec

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from starlette.concurrency import run_in_threadpool

from app import config
from app.db import SessionLocal
from app.routers.deals import chat_deal
from app.services.auth import get_user

router = APIRouter()
subscribers: dict[str, set[asyncio.Event]] = defaultdict(set)
REFRESH_SECONDS = 15


def available():
    return config.PROJECT_WEBSOCKET and not config.TIMEWEB_WSGI and (
        find_spec('wsproto') is not None or find_spec('websockets') is not None
    )


def notify(cid):
    for signal in subscribers.get(cid, ()):
        signal.set()


def authorized(socket, cid):
    try:
        with SessionLocal() as db:
            user = get_user(socket, db)
            chat_deal(db, user, cid)
    except HTTPException:
        return False
    return True


@router.websocket('/api/chats/{cid}/updates')
async def watch(socket: WebSocket, cid: str):
    scheme = 'https' if socket.url.scheme == 'wss' else 'http'
    origin = f'{scheme}://{socket.url.netloc}'
    if (not available() or socket.headers.get('origin') != origin
            or not await run_in_threadpool(authorized, socket, cid)):
        await socket.close(code=1008)
        return
    signal = asyncio.Event()
    subscribers[cid].add(signal)
    incoming = changed = None
    try:
        await socket.accept()
        incoming = asyncio.create_task(socket.receive())
        while True:
            changed = asyncio.create_task(signal.wait())
            done, _ = await asyncio.wait(
                (incoming, changed), timeout=REFRESH_SECONDS, return_when=asyncio.FIRST_COMPLETED,
            )
            if incoming in done:
                if incoming.result()['type'] != 'websocket.disconnect':
                    await socket.close(code=1008)
                return
            changed.cancel()
            await asyncio.gather(changed, return_exceptions=True)
            signal.clear()
            if not await run_in_threadpool(authorized, socket, cid):
                await socket.close(code=1008)
                return
            await socket.send_text('refresh')
    except WebSocketDisconnect:
        pass
    finally:
        if cid in subscribers:
            subscribers[cid].discard(signal)
            if not subscribers[cid]:
                del subscribers[cid]
        tasks = [task for task in (incoming, changed) if task is not None]
        for task in tasks:
            task.cancel()
        with suppress(asyncio.CancelledError):
            await asyncio.gather(*tasks, return_exceptions=True)
