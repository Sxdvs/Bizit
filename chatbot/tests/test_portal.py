"""Integration with PHP, two independent customers, and private storage."""

import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path
from uuid import uuid4

import httpx
import pytest


@pytest.fixture
def portal(tmp_path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    runner = Path(__file__).resolve().parents[1] / "run.py"
    env = dict(os.environ, BIZIT_STORAGE=str(tmp_path), BIZIT_LOCAL_DEMO="true")
    flags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    with subprocess.Popen(
        [sys.executable, str(runner), "--port", str(port)], env=env, creationflags=flags
    ) as process:
        try:
            with httpx.Client(base_url=url, trust_env=False) as probe:
                for _ in range(100):
                    assert process.poll() is None, "Check PHP 8.2+ and curl (BIZIT_PHP)"
                    try:
                        if probe.get("/").status_code == 200:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(0.1)
                else:
                    pytest.fail("Portal startup timeout")
            yield url
        finally:
            if process.poll() is None:
                process.send_signal(
                    signal.CTRL_BREAK_EVENT if sys.platform == "win32" else signal.SIGTERM
                )


def state(response):
    response.raise_for_status()
    return json.loads(re.search('id="portal-data">(.*?)</script>', response.text)[1])


def login(client, role="business"):
    csrf = state(client.get("/login.php"))["csrf"]
    data = dict(action="demo", role=role, csrf=csrf)
    if role == "business":
        data.update(
            action="register",
            name="Тест",
            company="Пример",
            email=uuid4().hex + "@example.test",
            password=uuid4().hex,
        )
    response = client.post("/login.php", data=data)
    assert response.url.path == ("/index.php" if role == "business" else "/dashboard.php")
    client.headers["X-CSRF-Token"] = state(response)["csrf"]


def test_customer_journey(portal):
    opts = dict(base_url=portal, follow_redirects=True, trust_env=False)
    chats = "/chat.php?path=chats"
    with httpx.Client(**opts) as client, httpx.Client(**opts) as other:
        assert client.get(chats).status_code == 403
        login(client)
        assert client.get(chats, headers={"X-CSRF-Token": ""}).status_code == 403
        path = chats + "/" + client.post(chats).json()["id"]
        login(other)
        assert other.get(path + "/messages").status_code == 404
        assert other.delete(path).status_code == 404
        assert other.post(path + "/import").status_code == 404
        for text in ["Сверка счетов", "Потеряли документ", "/готово"]:
            result = client.post(path + "/messages", json={"text": text, "request_id": str(uuid4())})
            assert result.is_success, result.text
        assert client.post(path + "/import").is_success
        assert client.post(path + "/import").status_code == 409
        draft = state(client.get("/diagnosis.php"))["diagnostic"]
        assert not draft["confirmed"]
        assert draft["answers"]["6"] == "Сверка счетов"
        assert "Потеряли документ" in draft["passport"]["specification"]["text"]
        data = dict(csrf=client.headers["X-CSRF-Token"], action="ad_diag_confirm")
        assert state(client.post("/diagnosis.php", data=data))["diagnostic"]["confirmed"]
        data.update(action="ad_diag_publish")
        response = client.post("/diagnosis.php", data=data)
        assert response.url.path == "/match.php"
        project = "/project.php?id=" + response.url.params["id"]
        assert client.post(path + "/import").json()["project"] == int(response.url.params["id"])
        assert client.delete(path).status_code == 204
        assert "Сверка счетов" in state(client.get(project))["content"]
        assert other.get(project).status_code == 404
        client.post("/index.php", data={**data, "action": "logout"})
        assert client.get(chats).status_code == 403
        login(client, "it")
        assert client.get(chats).status_code == 403
