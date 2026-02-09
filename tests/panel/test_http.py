from fastapi import FastAPI
from fastapi.testclient import TestClient

from panel.http import install_http_layer


def _build_app() -> FastAPI:
    app = FastAPI()
    install_http_layer(app)

    @app.get("/ok")
    async def ok():
        return {"ok": True}

    @app.get("/guild/1/fail")
    async def fail_api():
        raise RuntimeError("boom")

    @app.get("/page-fail")
    async def fail_page():
        raise RuntimeError("boom")

    return app


def test_adds_request_id_header():
    client = TestClient(_build_app())
    response = client.get("/ok")
    assert response.status_code == 200
    assert response.headers.get("X-Request-ID")
    assert response.headers.get("X-Frame-Options") == "SAMEORIGIN"
    assert response.headers.get("X-Content-Type-Options") == "nosniff"
    assert response.headers.get("Content-Security-Policy")


def test_api_unhandled_exception_returns_standard_json():
    client = TestClient(_build_app(), raise_server_exceptions=False)
    response = client.get("/guild/1/fail", headers={"accept": "application/json"})
    assert response.status_code == 500
    payload = response.json()
    assert payload["status"] == "error"
    assert payload["errorCode"] == "INTERNAL_SERVER_ERROR"
    assert payload["requestId"]


def test_html_unhandled_exception_returns_safe_message():
    client = TestClient(_build_app(), raise_server_exceptions=False)
    response = client.get("/page-fail", headers={"accept": "text/html"})
    assert response.status_code == 500
    assert "Erro interno do servidor." in response.text
