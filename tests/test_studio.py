from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from web_app import app


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setenv("VOYAGEGRAPH_DB_PATH", str(tmp_path / "studio.sqlite"))
    return TestClient(app), TestClient(app), TestClient(app)


def account(client, name):
    response = client.post(
        "/api/studio/register", json={"username": name, "password": "a-test-password-2027"}
    )
    assert response.status_code == 200, response.text
    assert "HttpOnly" in response.headers["set-cookie"]
    assert "SameSite=strict" in response.headers["set-cookie"]
    return response


def snapshot():
    day = str(date.today() + timedelta(days=7))
    return {
        "id": "sample-trip",
        "brief": {
            "origin": "Indore",
            "destination": "London",
            "departure": day,
            "return_date": day,
            "travelers": 2,
            "budget_inr": 80000,
        },
        "draft": {
            "days": [
                {
                    "day": 1,
                    "date": day,
                    "title": "Explore",
                    "activities": [
                        {"title": "Museum", "slot": "Morning", "detail": "Private notes"}
                    ],
                }
            ]
        },
        "budget_state": {"expenses": [{"description": "Private expenses"}]},
        "evidence": [],
    }


def test_permissions_and_revision(studio):
    a, b, stranger = studio
    account(a, "owner")
    account(b, "editor")
    assert stranger.get("/api/studio/trips").status_code == 401
    record = snapshot()
    created = a.post("/api/studio/trips", json={"record": record})
    assert created.status_code == 200, created.text
    trip = created.json()
    path = "/api/studio/trips/" + trip["id"]
    assert trip["version"] == 1
    assert b.get(path).status_code == 404
    assert a.get(path).json()["record"] == record
    view = a.post(path + "/shares", json={"role": "view"}).json()["token"]
    preview = stranger.post("/api/studio/shares/preview", json={"token": view})
    assert preview.status_code == 200
    assert "Private" not in preview.text
    assert b.post("/api/studio/shares/accept", json={"token": view}).status_code == 403
    token = a.post(path + "/shares", json={"role": "edit"}).json()["token"]
    assert stranger.post("/api/studio/shares/accept", json={"token": token}).status_code == 401
    assert b.post("/api/studio/shares/accept", json={"token": token}).json()["role"] == "editor"
    assert b.post("/api/studio/shares/accept", json={"token": token}).status_code == 404
    assert b.post(path + "/shares", json={"role": "view"}).status_code == 403
    record["draft"]["days"][0]["activities"][0]["title"] = "Gallery"
    update = {"record": record, "cloud_id": trip["id"], "version": 1}
    assert b.post("/api/studio/trips", json=update).json()["version"] == 2
    assert a.post("/api/studio/trips", json=update).status_code == 409
    assert a.get(path).json()["record"]["draft"]["days"][0]["activities"][0]["title"] == "Gallery"
    assert a.request("DELETE", path + "/shares", json={}).status_code == 200
    assert b.get(path).status_code == 404
    assert stranger.post("/api/studio/shares/preview", json={"token": view}).status_code == 404
    assert a.request("POST", "/api/studio/logout", json={}).status_code == 200
    assert a.get(path).status_code == 401


def test_invalid_account_payload_never_echoes_password(studio):
    a, _, _ = studio
    result = a.post("/api/studio/register", json={"username": "owner", "password": "secret"})
    assert result.status_code == 422
    assert "secret" not in result.text
    assert result.headers["cache-control"] == "no-store"
    result = a.post(
        "/api/studio/register",
        json={"username": "owner", "password": "a-test-password-2027"},
        headers={"Origin": "https://evil.example"},
    )
    assert result.status_code == 403


def test_invalid_day_rejected(studio):
    a, _, _ = studio
    account(a, "owner")
    record = snapshot()
    record["draft"]["days"][0]["date"] = "2020-01-01"
    assert a.post("/api/studio/trips", json={"record": record}).status_code == 422


def test_offline_shell_and_csp(studio):
    a, _, _ = studio
    worker = a.get("/service-worker.js")
    assert worker.status_code == 200
    assert "__ASSET_VERSION__" not in worker.text
    assert "url.pathname.startsWith('/api/')" in worker.text
    assert a.get("/trips").headers["content-security-policy"].startswith("default-src 'self'")
