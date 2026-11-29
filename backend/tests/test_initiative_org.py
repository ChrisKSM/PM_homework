import httpx
import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(monkeypatch):
    from services import initiative_org_service as svc

    svc._cache.clear()
    calls: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.path, request.headers.get("X-API-Key", "")))
        if request.url.path == "/rps/organization":
            return httpx.Response(
                200,
                json={
                    "data": {
                        "webOS PMO": {
                            "E1": ["고석민", "책임", "webOS PMO", "seokmin.koh@lge.com", "1"],
                        },
                        "TV SW개발1팀": {
                            "E2": ["홍길동", "선임", "TV SW개발1팀", "gildong.hong@lge.com", "2"],
                        },
                    }
                },
            )
        if request.url.raw_path == b"/mongodb/team_organizations/TV%20SW%EA%B0%9C%EB%B0%9C1%ED%8C%80":
            return httpx.Response(
                200,
                json={"parts": {"BSP파트": [{"ep_id": "E2"}]}, "team_staff": [{"email": "x@lge.com"}]},
            )
        return httpx.Response(404, json={})

    real_client = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(svc.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(svc.settings, "davis_db_api_key", "secret-key")
    monkeypatch.setattr(svc.settings, "davis_db_api_base_url", "https://davis.test")

    from main import app

    tc = TestClient(app)
    tc.calls = calls
    return tc


def test_teams_proxies_rps_organization_with_api_key(client):
    res = client.get("/api/initiative/org/teams")
    assert res.status_code == 200
    body = res.json()
    assert body["source"] == "davis-db-api"
    assert set(body["organization"]) == {"webOS PMO", "TV SW개발1팀"}
    assert body["organization"]["webOS PMO"]["E1"][3] == "seokmin.koh@lge.com"
    assert client.calls[0] == ("/rps/organization", "secret-key")


def test_team_parts_encodes_team_name(client):
    res = client.get("/api/initiative/org/teams/TV SW개발1팀/parts")
    assert res.status_code == 200
    body = res.json()
    assert body["parts"] == {"BSP파트": [{"ep_id": "E2"}]}
    assert body["team_staff"] == [{"email": "x@lge.com"}]


def test_team_parts_rejects_unknown_team(client):
    res = client.get("/api/initiative/org/teams/../parts")
    assert res.status_code in (400, 404)
    res = client.get("/api/initiative/org/teams/없는팀/parts")
    assert res.status_code == 404


def test_valid_api_key_variable_used_when_setting_empty(client, monkeypatch):
    from services import initiative_org_service as svc

    monkeypatch.setattr(svc.settings, "davis_db_api_key", "")
    monkeypatch.setenv("VALID_API_KEY", "from-valid-api-key")
    assert client.get("/api/initiative/org/teams").status_code == 200
    assert client.calls[-1] == ("/rps/organization", "from-valid-api-key")


def test_teams_503_without_api_key(client, monkeypatch):
    from services import initiative_org_service as svc

    for key in ("DAVIS_DB_API_KEY", "VALID_API_KEY", "REACT_APP_VALID_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(svc.settings, "davis_db_api_key", "")
    res = client.get("/api/initiative/org/teams")
    assert res.status_code == 503
    assert "VALID_API_KEY" in res.json()["detail"]
    assert client.get("/api/initiative/org/ping").json()["configured"] is False
