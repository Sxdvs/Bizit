"""Start the portal and its private chat API together on Windows or Linux."""

import argparse
import asyncio
import os
import socket
import subprocess
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from app import config
from app.main import app, lifespan


def run(port):
    os.chdir(Path(__file__).resolve().parent)  # PDF worker imports app.services
    php = os.getenv("BIZIT_PHP", "php")
    subprocess.run(
        [php, "-r", 'exit(PHP_VERSION_ID >= 80200 && extension_loaded("curl") ? 0 : 1);'], check=True
    )
    server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_level="warning"))
    exit_code = 0
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        env = dict(
            os.environ,
            BIZIT_CHAT_PORT=str(sock.getsockname()[1]),
            BIZIT_CHAT_TOKEN=app.state.token,
            BIZIT_STORAGE=str(config.STORAGE),
        )
        env.pop("POLZA_API_KEY", None)

        @asynccontextmanager
        async def portal_lifespan(application):
            async with lifespan(application):
                process = await asyncio.create_subprocess_exec(
                    php,
                    "-d",
                    "post_max_size=12M",
                    "-S",
                    f"127.0.0.1:{port}",
                    "-t",
                    "public",
                    env=env,
                    cwd=config.ROOT,
                )

                async def monitor():
                    nonlocal exit_code
                    code = await process.wait()
                    if not server.should_exit:
                        exit_code = code
                    server.should_exit = True

                watcher = asyncio.create_task(monitor())
                try:
                    yield
                finally:
                    if process.returncode is None:
                        process.terminate()
                    await watcher

        app.router.lifespan_context = portal_lifespan
        asyncio.run(server.serve(sockets=[sock]))
        if exit_code:
            raise SystemExit(exit_code)
        if not server.started:
            raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=3000)
    try:
        run(parser.parse_args().port)
    except (FileNotFoundError, subprocess.CalledProcessError):
        raise SystemExit("Нужен PHP 8.2+ с расширением curl в PATH или BIZIT_PHP.")
    except KeyboardInterrupt:
        pass
