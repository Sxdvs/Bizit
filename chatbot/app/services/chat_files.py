"""Validate attachments and return editable text without creating a chat message."""

import json
import subprocess
import sys


class AttachmentError(ValueError):
    pass


def read_pdf(data, *, labeled=False):
    command = [sys.executable, "-m", "app.services.pdf_text"]
    if labeled:
        command.append("--chat")
    try:
        job = subprocess.run(
            command,
            input=data,
            capture_output=True,
            timeout=12,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0,
        )
        job.check_returncode()
        result = json.loads(job.stdout)
    except subprocess.TimeoutExpired as error:
        raise AttachmentError("PDF слишком сложен для обработки. Разбейте его на части.") from error
    except (subprocess.CalledProcessError, ValueError, OSError) as error:
        raise AttachmentError("Не удалось прочитать PDF") from error
    if "error" in result:
        raise AttachmentError(result["error"])
    return result
