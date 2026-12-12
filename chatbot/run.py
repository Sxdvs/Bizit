"""Start the portal and its private chat API together on Windows or Linux."""

import argparse
import asyncio
import os
import shutil
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path

import uvicorn
from app import config
from app.main import app, lifespan


def php_candidates():
    override = os.getenv("BIZIT_PHP")
    if override:
        yield override, []
        return

    if sys.platform == "win32":
        bundled = config.ROOT / "runtime" / "php" / "php.exe"
        if bundled.is_file():
            yield str(bundled), ["-n", "-d", "extension_dir=runtime/php/ext", "-d", "extension=curl"]

    installed = shutil.which("php")
    if installed:
        yield installed, []

    if sys.platform == "win32":
        local = os.getenv("LOCALAPPDATA")
        if local:
            packages = Path(local) / "Microsoft" / "WinGet" / "Packages"
            for package in sorted(packages.glob("PHP.PHP.*_Microsoft.Winget.Source*"), reverse=True):
                for php in [package / "php.exe", *package.glob("*/php.exe")]:
                    if php.is_file():
                        yield str(php), []


def php_probe(command):
    return subprocess.run(
        [*command, "-r", 'exit(PHP_VERSION_ID < 80200 ? 82 : (extension_loaded("curl") ? 0 : 83));'],
        capture_output=True,
        text=True,
        errors="replace",
        timeout=15,
        cwd=config.ROOT,
    )


def php_command():
    problems = []
    for php, options in php_candidates():
        command = [php, *options]
        try:
            result = php_probe(command)
            if result.returncode == 83 and sys.platform == "win32":
                # Windows PHP ships the DLL separately. Enable it for this process only.
                binary = Path(shutil.which(php) or php)
                dll = (config.ROOT / binary).resolve().parent / "ext" / "php_curl.dll"
                if dll.is_file():
                    # The Windows CLI can lose Cyrillic characters in absolute arguments.
                    try:
                        extension = os.path.relpath(dll, config.ROOT)
                    except ValueError:  # PHP and the project are on different drives.
                        extension = str(dll)
                    command.extend(["-d", f"extension={extension}"])
                    result = php_probe(command)
        except (OSError, subprocess.TimeoutExpired) as error:
            problems.append(f"{php}: {error}")
            continue

        if result.returncode == 0:
            return command
        if result.returncode == 82:
            detail = "версия ниже 8.2"
        elif result.returncode == 83:
            detail = "не удалось загрузить cURL"
        elif sys.platform == "win32" and result.returncode == 0xC0000135:
            detail = "не найдена библиотека DLL. Установите Microsoft Visual C++ Redistributable"
        else:
            detail = f"PHP завершился с кодом {result.returncode}"
        diagnostic = (result.stderr or result.stdout).strip()
        if diagnostic:
            detail += f". {diagnostic}"
        problems.append(f"{php}: {detail}")

    if not problems:
        problems.append("PHP не найден. Укажите полный путь в BIZIT_PHP или добавьте PHP в PATH.")
    if sys.platform == "win32":
        problems.append(
            "Если PHP не установлен, откройте Windows-архив Bizit с PHP или выполните "
            "winget install -e --id PHP.PHP.8.4 --source winget."
        )
    raise SystemExit("\n".join(problems))


def run(port):
    php = php_command()
    os.chdir(Path(__file__).resolve().parent)  # PDF worker imports app.services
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
                    *php,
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
    except KeyboardInterrupt:
        pass
