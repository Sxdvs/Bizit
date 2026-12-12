from asyncio import TimeoutError

try:
    from asyncio import timeout
except ImportError:
    from async_timeout import timeout

__all__ = ['TimeoutError', 'timeout']
