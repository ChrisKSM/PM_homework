import base64
import json

import httpx
import pytest
from fastapi.testclient import TestClient

META_FIELDS = [
    {"fieldId": "summary", "name": "Summary", "required": True},
    {"fieldId": "issuetype", "name": "Issue Type", "required": True},
    {"fieldId": "project", "name": "Project", "required": True},
    {"fieldId": "labels", "name": "Labels", "required": False},
    {"fieldId": "components", "name": "Component/s", "required": True,
     "allowedValues": [{"name": "NA"}, {"name": "APP.SOUND"}]},
    {"fieldId": "assignee", "name": "Assignee", "required": False},
    {"fieldId": "customfield_35455", "name": "Grouping_cf", "required": True,
     "allowedValues": [{"value": "Required"}, {"value": "Desired"}, {"value": "Nice To Have"}]},
    {"fieldId": "customfield_99001", "name": "Scope of Change", "required": False,
     "allowedValues": [{"value": "NA"}, {"value": "Local change"}]},
    {"fieldId": "customfield_35541", "name": "SRS작성필요여부", "required": False,
     "allowedValues": [{"value": "유지"}, {"value": "신규"}]},
]


@pytest.fixture
def env(monkeypatch):
    from services import initiative_create_service as svc
    from services import initiative_org_service as org

    svc._meta_cache.clear()
    calls: list[dict] = []
    reject: dict[str, str] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.url.host == "jira.test":
            assert path.startswith("/issue/"), path
            path = path[len("/issue"):]
        entry = {"method": request.method, "host": request.url.host, "path": path, "headers": dict(request.headers)}
        if request.method == "POST":
            entry["body"] = json.loads(request.content)
        calls.append(entry)
        if path == "/rest/api/2/issue/createmeta/TVPLAT/issuetypes":
            return httpx.Response(200, json={"values": [{"id": "10900", "name": "Initiative"}]})
        if path == "/rest/api/2/issue/createmeta/TVPLAT/issuetypes/10900":
            return httpx.Response(200, json={"values": META_FIELDS, "isLast": True})
        if request.method == "POST" and path in ("/jira/issue", "/rest/api/2/issue"):
            if reject.get("__status__") == "401":
                return httpx.Response(401, json={"errorMessages": ["Unauthorized"]})
            fields = entry["body"]["fields"]
            bad = {k: v for k, v in reject.items() if k in fields}
            if bad:
                body = {"errorMessages": [], "errors": bad}
                if path == "/jira/issue":
                    body = {"detail": f"Jira 400: {json.dumps(body)}"}
                return httpx.Response(400, json=body)
            created = {"id": "1001", "key": "TVPLAT-900001", "self": "x"}
            return httpx.Response(201, json={"data": created} if path == "/jira/issue" else created)
        return httpx.Response(404, json={})

    real = httpx.AsyncClient

    def fake_client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return real(*args, **kwargs)

    monkeypatch.setattr(svc.httpx, "AsyncClient", fake_client)
    monkeypatch.setattr(svc.settings, "tvjira_base_url", "http://jira.test/issue")
    monkeypatch.setattr(svc, "_tvjira_token", lambda: "pat-token")
    monkeypatch.setattr(org.settings, "davis_db_api_key", "davis-key")
    monkeypatch.setattr(org.settings, "davis_db_api_base_url", "https://davis.test")
    monkeypatch.delenv("INITIATIVE_CREATE_TOKEN_MODE", raising=False)

    from main import app

    return TestClient(app), calls, reject


FORM = {
    "project": {"key": "OTHER"},
    "issuetype": {"name": "Bug"},
    "summary": "[PRD 1] 테스트 Initiative",
    "labels": ["Created_By_Davis"],
    "components": [{"name": "APP.SOUND"}],
    "assignee": {"name": "seokmin.koh"},
    "customfield_35455": {"value": "Required"},
    "customfield_35541": {"value": "변경"},
    "customfield_37112": "||마일스톤||",
    "scopeOfChange": {"value": "Local change"},
    "reporter": {"name": "someone.else"},
}


def _creates(calls):
    return [c for c in calls if c["method"] == "POST"]


def test_preflight_resolves_scope_and_reports_meta_issues(env):
    client, _calls, _ = env
    res = client.post("/api/initiative/create/preflight", json={"fields": FORM})
    assert res.status_code == 200
    body = res.json()
    f = body["fields"]
    assert f["project"] == {"key": "TVPLAT"} and f["issuetype"] == {"name": "Initiative"}
    assert f["labels"][0] == "Created_By_Davis"
    assert body["scopeOfChangeField"] == "customfield_99001"
    assert f["customfield_99001"] == {"value": "Local change"}
    assert "reporter" in body["ignoredKeys"]
    assert "assignee" in body["ignoredKeys"] and f["assignee"] == {"name": None}
    checks = body["checks"]
    assert "customfield_37112" in checks["notOnScreen"]
    assert checks["invalidValues"][0]["field"] == "customfield_35541"


def test_create_via_davis_with_ad_headers_and_drops_invalid(env):
    client, calls, _ = env
    res = client.post(
        "/api/initiative/create",
        json={"fields": FORM, "auth": {"mode": "ad", "jiraId": "seokmin.koh", "password": "pw!"}},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["key"] == "TVPLAT-900001"
    assert body["url"] == "http://jira.test/issue/browse/TVPLAT-900001"
    assert body["via"] == "davis-db-api"
    dropped = {d["field"] for d in body["droppedFields"]}
    assert dropped == {"customfield_37112", "customfield_35541"}
    post = _creates(calls)[0]
    assert post["host"] == "davis.test" and post["path"] == "/jira/issue"
    assert post["headers"]["x-api-key"] == "davis-key"
    assert post["headers"]["x-jira-id"] == "seokmin.koh"
    assert post["headers"]["x-jira-password"] == "pw!"
    sent = post["body"]["fields"]
    assert sent["project"] == {"key": "TVPLAT"} and "reporter" not in sent
    assert sent["assignee"] == {"name": None}
    assert sent["customfield_99001"] == {"value": "Local change"}


def test_create_falls_back_when_jira_requires_assignee(env):
    client, calls, reject = env
    reject["assignee"] = "Issues must be assigned."
    res = client.post(
        "/api/initiative/create",
        json={"fields": FORM, "auth": {"mode": "ad", "jiraId": "seokmin.koh", "password": "pw"}},
    )
    assert res.status_code == 200, res.text
    assert any(d["field"] == "assignee" for d in res.json()["droppedFields"])
    posts = _creates(calls)
    assert posts[0]["body"]["fields"]["assignee"] == {"name": None}
    assert "assignee" not in posts[1]["body"]["fields"]


def test_create_retries_without_fields_jira_rejects(env):
    client, calls, reject = env
    reject["customfield_35455"] = "Option value 'Required' is not valid"
    res = client.post(
        "/api/initiative/create",
        json={"fields": FORM, "auth": {"mode": "ad", "jiraId": "seokmin.koh", "password": "pw"}},
    )
    assert res.status_code == 200, res.text
    assert any(d["field"] == "customfield_35455" and "Jira 거부" in d["reason"] for d in res.json()["droppedFields"])
    posts = _creates(calls)
    assert len(posts) == 2 and "customfield_35455" not in posts[1]["body"]["fields"]


def test_create_strict_returns_field_errors(env):
    client, calls, reject = env
    reject["customfield_35455"] = "bad option"
    res = client.post(
        "/api/initiative/create",
        json={"fields": FORM, "auth": {"mode": "ad", "jiraId": "seokmin.koh", "password": "pw"}, "dropInvalid": False},
    )
    assert res.status_code == 400
    assert res.json()["detail"]["fieldErrors"] == {"customfield_35455": "bad option"}
    assert len(_creates(calls)) == 1


def test_create_without_davis_key_uses_basic_auth(env, monkeypatch):
    from services import initiative_org_service as org

    monkeypatch.setattr(org.settings, "davis_db_api_key", "")
    for k in ("DAVIS_DB_API_KEY", "VALID_API_KEY", "REACT_APP_VALID_API_KEY"):
        monkeypatch.delenv(k, raising=False)
    client, calls, _ = env
    res = client.post(
        "/api/initiative/create",
        json={"fields": FORM, "auth": {"mode": "ad", "jiraId": "seokmin.koh", "password": "pw"}},
    )
    assert res.status_code == 200, res.text
    assert res.json()["via"] == "tvjira-basic"
    post = _creates(calls)[0]
    assert post["host"] == "jira.test" and post["path"] == "/rest/api/2/issue"
    assert post["headers"]["authorization"] == "Basic " + base64.b64encode(b"seokmin.koh:pw").decode()


def test_input_validation(env):
    client, calls, _ = env
    bad_id = client.post("/api/initiative/create", json={"fields": FORM, "auth": {"mode": "ad", "jiraId": "a b", "password": "x"}})
    assert bad_id.status_code == 400
    no_pw = client.post("/api/initiative/create", json={"fields": FORM, "auth": {"mode": "ad", "jiraId": "seokmin.koh"}})
    assert no_pw.status_code == 400
    bad_po = dict(FORM, customfield_35456=[{"name": "x; drop"}])
    assert client.post("/api/initiative/create/preflight", json={"fields": bad_po}).status_code == 400
    bad_date = dict(FORM, duedate="2026/12/31")
    assert client.post("/api/initiative/create/preflight", json={"fields": bad_date}).status_code == 400
    no_summary = {k: v for k, v in FORM.items() if k != "summary"}
    assert client.post("/api/initiative/create/preflight", json={"fields": no_summary}).status_code == 400
    assert _creates(calls) == []


def test_token_mode_is_default_and_can_be_disabled(env, monkeypatch):
    client, calls, _ = env
    assert client.get("/api/initiative/create/meta").json()["auth"]["token"] is True
    res = client.post("/api/initiative/create", json={"fields": FORM, "auth": {"mode": "token"}})
    assert res.status_code == 200, res.text
    assert res.json()["via"] == "tvjira-token"
    post = _creates(calls)[0]
    assert post["host"] == "jira.test" and post["headers"]["authorization"] == "Bearer pat-token"

    monkeypatch.setenv("INITIATIVE_CREATE_TOKEN_MODE", "false")
    assert client.get("/api/initiative/create/meta").json()["auth"]["token"] is False
    off = client.post("/api/initiative/create", json={"fields": FORM, "auth": {"mode": "token"}})
    assert off.status_code == 400 and "INITIATIVE_CREATE_TOKEN_MODE=false" in off.json()["detail"]
    assert len(_creates(calls)) == 1


@pytest.mark.parametrize(
    ("auth", "no_davis", "expect"),
    [
        ({"mode": "token"}, False, "TVJIRA_API_TOKEN"),
        ({"mode": "ad", "jiraId": "seokmin.koh", "password": "pw"}, False, "VALID_API_KEY"),
        ({"mode": "ad", "jiraId": "seokmin.koh", "password": "pw"}, True, "TV Jira 인증 실패"),
    ],
)
def test_401_message_names_the_failing_path(env, monkeypatch, auth, no_davis, expect):
    from services import initiative_org_service as org

    if no_davis:
        monkeypatch.setattr(org.settings, "davis_db_api_key", "")
        for k in ("DAVIS_DB_API_KEY", "VALID_API_KEY", "REACT_APP_VALID_API_KEY"):
            monkeypatch.delenv(k, raising=False)
    client, _calls, reject = env
    reject["__status__"] = "401"
    res = client.post("/api/initiative/create", json={"fields": FORM, "auth": auth})
    assert res.status_code == 401
    message = res.json()["detail"]["message"]
    assert expect in message and "HTTP 401" in message and "Unauthorized" in message
