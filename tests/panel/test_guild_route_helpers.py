from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from panel.routes.guild import _normalize_section, _wants_json_response
from panel.routes.guild_helpers import _parse_int_field


def test_normalize_section_defaults_to_basico_when_missing():
    assert _normalize_section("") == "sec-basico"
    assert _normalize_section(None) == "sec-basico"


def test_normalize_section_alias_kept():
    assert _normalize_section("basico") == "sec-basico"
    assert _normalize_section("canais") == "sec-canais"


def test_wants_json_response_for_fetch_header():
    app = FastAPI()

    @app.get("/probe")
    async def probe(request: Request):
        return {"ok": _wants_json_response(request)}

    client = TestClient(app)
    response = client.get("/probe", headers={"x-requested-with": "fetch"})
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_wants_json_response_for_accept_header():
    app = FastAPI()

    @app.get("/probe")
    async def probe(request: Request):
        return {"ok": _wants_json_response(request)}

    client = TestClient(app)
    response = client.get("/probe", headers={"accept": "application/json"})
    assert response.status_code == 200
    assert response.json()["ok"] is True


def test_parse_int_field_absent_does_not_error():
    class _Form:
        @staticmethod
        def get(_name):
            return None

    errors = []
    value = _parse_int_field(_Form(), "xp_message_points", 0, 1000, errors)
    assert value is None
    assert errors == []


def test_parse_int_field_invalid_still_errors():
    class _Form:
        @staticmethod
        def get(_name):
            return "abc"

    errors = []
    value = _parse_int_field(_Form(), "xp_message_points", 0, 1000, errors)
    assert value is None
    assert errors
