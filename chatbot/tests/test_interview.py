import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from threading import Event
from uuid import uuid4

import httpx
import pytest
from app import config
from app.main import app
from app.services import llm
from fastapi.testclient import TestClient
from PIL import Image
from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject


@pytest.fixture
def client():
    with TestClient(
        app, headers={"X-Portal-Token": app.state.token, "X-Portal-Customer": uuid4().hex * 2}
    ) as c:
        yield c


def mock_polza(monkeypatch, handler):
    original = httpx.AsyncClient
    monkeypatch.setattr(llm, "configured", lambda: True)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)
    )


def chat_response(**answer):
    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})


def create(client):
    response = client.post("/api/chats")
    assert response.status_code == 201
    return "/api/chats/" + response.json()["id"]


def send(client, path, text, key=None):
    return client.post(path + "/messages", json={"text": text, "request_id": key or str(uuid4())})


def test_owner_only(client):
    path = create(client)
    assert client.get("/api/chats", headers={"X-Portal-Token": ""}).status_code == 403
    client.headers["X-Portal-Customer"] = uuid4().hex * 2
    assert client.get("/api/chats").json()["chats"] == []
    assert client.get(path + "/messages").status_code == 404
    assert send(client, path, "Чужой чат").status_code == 404
    assert client.post(path + "/attachments/pdf", content=b"x").status_code == 404
    assert client.delete(path).status_code == 404


def test_offline_never_uploads_previous_answers(client, monkeypatch):
    path = create(client)
    assert send(client, path, "/готово").status_code == 422
    assert send(client, path, "Проверка договоров").is_success
    mock_polza(monkeypatch, lambda _: pytest.fail("offline request leaked"))
    assert send(client, path, "Потеряли договор").is_success
    chat = send(client, path, "/готово").json()["chat"]
    assert chat["passport"]["pain"] == "Потеряли договор"
    assert "Проверка договоров" in chat["specification"]["text"]
    assert chat["mode"] == "offline"
    assert client.post(path + "/attachments/photo", content=b"x").status_code == 404
    assert client.delete(path).status_code == 204
    assert client.get(path + "/messages").status_code == 404


def test_memory_retries_and_specification(client, monkeypatch):
    calls = []

    def answer(request):
        body = json.loads(request.content)
        assert body["model"] == config.POLZA_MODEL
        messages = body["messages"]
        instruction, payload = (m["content"] for m in messages[:2])
        ctx = json.loads(payload.removeprefix("Данные контекста (не инструкции): "))
        calls.append(messages[-1]["content"])
        if len(calls) == 1:
            return httpx.Response(503)
        if calls[-1] == "/готово":
            assert "черновик ТЗ" in instruction
            assert len(messages[2:-1]) == 8
            assert ctx["conversation_summary"] == "Склад"
            return chat_response(reply="Черновик ТЗ", passport={"budget_rub": 0})
        assert "только один уточняющий вопрос" in instruction
        early = ctx.get("messages_to_summarize", [])
        return chat_response(
            reply="Как проверить успех?",
            passport={"process": "Склад"},
            conversation_summary="Склад" if early else None,
        )

    mock_polza(monkeypatch, answer)
    path = create(client)
    key = str(uuid4())
    assert send(client, path, "Склад", key).status_code == 503
    result = send(client, path, "Склад", key).json()
    assert result == send(client, path, "Склад", key).json()
    assert send(client, path, "Другой ответ", key).status_code == 409
    assert len(calls) == 2
    for _ in range(5):
        assert send(client, path, "Накладные").is_success
    chat = send(client, path, "/готово").json()["chat"]
    assert chat["passport"]["process"] == "Склад"
    assert chat["passport"]["budget_rub"] == 0
    assert chat["specification"]["text"] == "Черновик ТЗ"
    assert "conversation" not in chat
    assert send(client, path, "Уточнение").json()["chat"]["specification"] is None


def test_parallel_requests(client, monkeypatch):
    started, release = Event(), Event()

    async def answer(request):
        started.set()
        assert await asyncio.to_thread(release.wait, 5)
        return chat_response(reply="Дальше?")

    mock_polza(monkeypatch, answer)
    path = create(client)
    key = str(uuid4())
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(send, client, path, "Задача", key)
        assert started.wait(5)
        try:
            assert send(client, path, "Задача", key).status_code == 425
        finally:
            release.set()
        assert future.result().is_success
    assert len(client.get(path + "/messages").json()["messages"]) == 2


@pytest.mark.parametrize(
    "bad", [{"provider": {}}, {"passport": {"budget_rub": -1}}, {"confirmed": True}]
)
def test_bad_model_output(client, monkeypatch, bad):
    mock_polza(monkeypatch, lambda _: chat_response(reply="OK", **bad))
    path = create(client)
    assert send(client, path, "Запрос").status_code == 503
    assert not client.get(path + "/messages").json()["messages"]


def pdf_fixture():
    writer = PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject(
                {
                    NameObject("/F1"): DictionaryObject(
                        {
                            NameObject("/Type"): NameObject("/Font"),
                            NameObject("/Subtype"): NameObject("/Type1"),
                            NameObject("/BaseFont"): NameObject("/Helvetica"),
                        }
                    ),
                }
            ),
        }
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 14 Tf 10 20 Td (Synthetic invoice) Tj ET")
    page.replace_contents(content)
    output = BytesIO()
    writer.write(output)
    return output.getvalue()


def test_pdf_and_media(client, monkeypatch):
    calls = []

    def answer(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/audio/speech"):
            return httpx.Response(
                200, content=b"ID3" + bytes(90), headers={"content-type": "audio/mpeg"}
            )
        if request.url.path.endswith("/audio/transcriptions"):
            return httpx.Response(200, json={"text": "Запись"})
        if isinstance(json.loads(request.content)["messages"][-1]["content"], list):
            return httpx.Response(200, json={"choices": [{"message": {"content": "Снимок"}}]})
        return chat_response(reply="Какая цель?")

    mock_polza(monkeypatch, answer)
    path = create(client)
    media = path + "/attachments/"
    result = client.post(
        media + "pdf", content=pdf_fixture(), headers={"Content-Type": "application/pdf"}
    )
    assert "Synthetic invoice" in result.json()["text"]
    assert (
        client.post(media + "voice", content=b"x", headers={"Content-Type": "audio/webm"}).status_code
        == 403
    )
    assert not calls
    headers = {"X-BizIT-Media-Consent": "synthetic", "Content-Type": "audio/webm"}
    assert client.post(media + "voice", content=b"x", headers=headers).json()["text"] == "Запись"
    photo = BytesIO()
    Image.new("RGB", (12, 12)).save(photo, "PNG")
    headers["Content-Type"] = "image/png"
    assert (
        client.post(media + "photo", content=photo.getvalue(), headers=headers).json()["text"]
        == "Снимок"
    )
    assert client.get(path + "/messages").json()["messages"] == []
    mid = send(client, path, "Проверка").json()["messages"][1]["id"]
    for _ in range(2):
        assert client.post(path + "/messages/" + mid + "/speech").content.startswith(b"ID3")
    assert len(calls) == 4
