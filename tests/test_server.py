"""HTTP API: auth, rate limiting, projects, sessions, research runs, approvals, controls."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from server.app import create_app


@pytest.fixture()
def api_settings(settings, tmp_path):
    return settings.model_copy(
        deep=True,
        update={
            "database_url": f"sqlite:///{tmp_path / 'api.db'}",
            "artifacts_dir": str(tmp_path / "artifacts"),
        },
    )


@pytest.fixture()
def client(api_settings):
    with TestClient(create_app(api_settings)) as test_client:
        yield test_client


def _make_project_and_session(client: TestClient) -> tuple[str, str]:
    project = client.post(
        "/api/projects",
        json={"name": "api-project", "objective": "Study RL robustness on grid tasks"},
    ).json()
    session = client.post(f"/api/projects/{project['id']}/sessions", json={}).json()
    return project["id"], session["id"]


# ---------------------------------------------------------------------------
# system endpoints
# ---------------------------------------------------------------------------
def test_health_is_public(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "NEXUS LAB"
    assert body["emergency_stop"] is False


def test_settings_never_leak_secrets(client, api_settings):
    api_settings.openai_api_key = "sk-secret"
    response = client.get("/api/settings")
    assert response.status_code == 200
    assert "openai_api_key" not in response.json()
    assert response.json()["app_name"] == "NEXUS LAB"


def test_agents_endpoints(client):
    agents = client.get("/api/agents").json()
    assert len(agents) == 15
    detail = client.get("/api/agents/PI").json()
    assert detail["name"] == "Principal Investigator"
    assert client.get("/api/agents/NOPE").status_code == 404


def test_models_endpoint(client):
    body = client.get("/api/models").json()
    assert body["mode"] == "mock"
    assert "mock" in body["providers"]


def test_stats_endpoint(client):
    body = client.get("/api/stats").json()
    assert body["projects"] == 0
    assert body["emergency_stop"] is False


# ---------------------------------------------------------------------------
# auth and rate limiting
# ---------------------------------------------------------------------------
def test_bearer_auth_when_configured(api_settings):
    secured = api_settings.model_copy(update={"api_key": "topsecret"})
    with TestClient(create_app(secured)) as client:
        assert client.get("/api/health").status_code == 200
        assert client.get("/api/agents").status_code == 401
        assert (
            client.get("/api/agents", headers={"Authorization": "Bearer wrong"}).status_code
            == 401
        )
        assert (
            client.get("/api/agents", headers={"Authorization": "Bearer topsecret"}).status_code
            == 200
        )


def test_rate_limit(api_settings):
    limited = api_settings.model_copy(update={"rate_limit_per_minute": 2})
    with TestClient(create_app(limited)) as client:
        assert client.get("/api/agents").status_code == 200
        assert client.get("/api/agents").status_code == 200
        assert client.get("/api/agents").status_code == 429


# ---------------------------------------------------------------------------
# projects and sessions
# ---------------------------------------------------------------------------
def test_project_crud(client):
    created = client.post(
        "/api/projects", json={"name": "p1", "objective": "objective one"}
    )
    assert created.status_code == 201
    project_id = created.json()["id"]

    listed = client.get("/api/projects").json()
    assert [p["id"] for p in listed] == [project_id]
    detail = client.get(f"/api/projects/{project_id}").json()
    assert detail["objective"] == "objective one"
    assert client.get("/api/projects/missing").status_code == 404


def test_project_validation(client):
    assert client.post("/api/projects", json={"name": "", "objective": "x"}).status_code == 422
    assert client.post("/api/projects", json={"name": "x"}).status_code == 422


def test_session_lifecycle_endpoints(client):
    project_id, session_id = _make_project_and_session(client)
    assert client.post("/api/projects/missing/sessions", json={}).status_code == 404

    sessions = client.get("/api/sessions", params={"project_id": project_id}).json()
    assert [s["id"] for s in sessions] == [session_id]
    detail = client.get(f"/api/sessions/{session_id}").json()
    assert detail["status"] == "OBJECTIVE_RECEIVED"
    assert detail["current_state"] == "OBJECTIVE_RECEIVED"
    assert detail["checkpoint_keys"] == []
    assert detail["lifecycle"][0] == "OBJECTIVE_RECEIVED"
    assert client.get("/api/sessions/missing").status_code == 404


def test_session_custom_limits(client):
    project = client.post(
        "/api/projects", json={"name": "p", "objective": "o"}
    ).json()
    session = client.post(
        f"/api/projects/{project['id']}/sessions",
        json={"budget_limit_usd": 1.5, "time_limit_seconds": 60, "max_iterations": 2},
    ).json()
    assert session["budget_limit_usd"] == 1.5
    assert session["time_limit_seconds"] == 60
    assert session["max_iterations"] == 2


# ---------------------------------------------------------------------------
# research runs
# ---------------------------------------------------------------------------
def test_run_session_advances_the_lifecycle(client):
    _, session_id = _make_project_and_session(client)
    run = client.post(
        f"/api/sessions/{session_id}/run", json={"smoke": True, "max_steps": 2}
    ).json()
    assert run["status"] == "paused"
    assert run["steps"] == 2
    assert run["current_state"] == "LITERATURE_REVIEW"
    assert run["completed_states"] == ["OBJECTIVE_RECEIVED", "SAFETY_REVIEW"]

    tasks = client.get(f"/api/sessions/{session_id}/tasks").json()
    assert [t["agent_id"] for t in tasks] == ["PI", "SAFETY"]
    assert all(t["status"] == "completed" for t in tasks)
    messages = client.get(f"/api/sessions/{session_id}/messages").json()
    assert {m["sender"] for m in messages} == {"PI", "SAFETY"}

    again = client.post(f"/api/sessions/{session_id}/run", json={"max_steps": 1}).json()
    assert again["current_state"] == "GAP_DISCOVERY"


def test_run_requires_existing_session(client):
    assert client.post("/api/sessions/missing/run", json={}).status_code == 404


def test_completed_session_cannot_rerun(client):
    _, session_id = _make_project_and_session(client)
    client.post(f"/api/sessions/{session_id}/cancel")
    assert client.post(f"/api/sessions/{session_id}/run", json={}).status_code == 409
    assert client.post(f"/api/sessions/{session_id}/resume", json={}).status_code == 409


def test_pause_and_cancel(client):
    _, session_id = _make_project_and_session(client)
    client.post(f"/api/sessions/{session_id}/run", json={"max_steps": 1})
    paused = client.post(f"/api/sessions/{session_id}/pause").json()
    assert paused["status"] == "paused"
    cancelled = client.post(f"/api/sessions/{session_id}/cancel").json()
    assert cancelled["status"] == "cancelled"
    assert cancelled["current_state"] == "CANCELLED"


def test_approval_flow_through_api(client):
    _, session_id = _make_project_and_session(client)
    # walk to the approval gate
    client.post(f"/api/sessions/{session_id}/run", json={"max_steps": 6})
    blocked = client.post(f"/api/sessions/{session_id}/run", json={}).json()
    assert blocked["status"] == "awaiting_approval"
    assert blocked["awaiting_approval_id"]

    approvals = client.get("/api/approvals", params={"status": "pending"}).json()
    assert len(approvals) == 1
    approval_id = approvals[0]["id"]
    assert client.get(f"/api/sessions/{session_id}/approvals").json()[0]["id"] == approval_id

    decided = client.post(
        f"/api/approvals/{approval_id}/decide", json={"approve": True, "note": "go"}
    ).json()
    assert decided["status"] == "approved"
    assert client.post(f"/api/approvals/{approval_id}/decide", json={"approve": False}).status_code == 400
    assert client.post("/api/approvals/missing/decide", json={"approve": True}).status_code == 400

    resumed = client.post(
        f"/api/sessions/{session_id}/resume", json={"max_steps": 1}
    ).json()
    assert resumed["steps"] == 1
    assert resumed["current_state"] == "CODE_GENERATION"
    assert client.get(f"/api/sessions/{session_id}/approvals", params={"status": "approved"}).json()


def test_artifact_content_endpoint(client):
    _, session_id = _make_project_and_session(client)
    client.post(f"/api/sessions/{session_id}/run", json={"max_steps": 1})
    artifacts = client.get(f"/api/sessions/{session_id}/artifacts").json()
    assert len(artifacts) == 1
    assert artifacts[0]["kind"] == "plan"
    detail = client.get(f"/api/artifacts/{artifacts[0]['id']}").json()
    assert detail["sha256"] == artifacts[0]["sha256"]
    content = client.get(f"/api/artifacts/{artifacts[0]['id']}/content").json()
    assert content["kind"] == "plan"
    assert "objective" in content["content"]
    assert client.get("/api/artifacts/missing").status_code == 404
    assert client.get("/api/artifacts/missing/content").status_code == 404


def test_graph_and_memory_endpoints(client):
    _, session_id = _make_project_and_session(client)
    client.post(f"/api/sessions/{session_id}/run", json={"max_steps": 2})
    graph = client.get(f"/api/sessions/{session_id}/graph").json()
    assert graph == {"nodes": [], "edges": []}
    memory = client.get(f"/api/sessions/{session_id}/memory").json()
    assert memory["records"] == []
    search = client.get(f"/api/sessions/{session_id}/memory", params={"q": "nothing"}).json()
    assert search["hits"] == []


# ---------------------------------------------------------------------------
# controls
# ---------------------------------------------------------------------------
def test_emergency_stop_blocks_runs(client):
    _, session_id = _make_project_and_session(client)
    engaged = client.post(
        "/api/controls/emergency-stop", json={"engaged": True, "reason": "drill"}
    ).json()
    assert engaged["emergency_stop"] is True
    assert client.get("/api/controls").json()["emergency_stop"] is True
    assert client.get("/api/health").json()["emergency_stop"] is True

    run = client.post(f"/api/sessions/{session_id}/run", json={}).json()
    assert run["status"] == "paused"
    assert "emergency" in run["reason"]
    assert client.get(f"/api/sessions/{session_id}/tasks").json() == []

    cleared = client.post("/api/controls/emergency-stop", json={"engaged": False}).json()
    assert cleared["emergency_stop"] is False


# ---------------------------------------------------------------------------
# built frontend serving
# ---------------------------------------------------------------------------
def test_frontend_is_served_when_built(api_settings, tmp_path):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><div id='root'>NEXUS UI</div>")
    (dist / "assets" / "app.js").write_text("console.log(1)")
    settings = api_settings.model_copy(update={"frontend_dist": str(dist)})
    with TestClient(create_app(settings)) as client:
        assert "NEXUS UI" in client.get("/").text
        assert client.get("/assets/app.js").status_code == 200
        # client-side deep links fall back to the SPA shell
        assert "NEXUS UI" in client.get("/projects/abc").text
        # the API keeps priority over the static mount
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/docs").status_code == 200


def test_frontend_not_mounted_without_build(api_settings, tmp_path):
    settings = api_settings.model_copy(update={"frontend_dist": str(tmp_path / "missing")})
    with TestClient(create_app(settings)) as client:
        assert client.get("/").status_code == 404
        assert client.get("/api/health").status_code == 200
