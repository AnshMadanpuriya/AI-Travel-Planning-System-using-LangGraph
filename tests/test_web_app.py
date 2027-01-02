from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

import web_app

client = TestClient(web_app.app)


@pytest.mark.parametrize(
    "page",
    [
        "/",
        "/destinations",
        "/destinations/kerala",
        "/destinations/bali",
        "/plan",
        "/flights",
        "/stays",
        "/experiences",
        "/weather",
        "/routes",
        "/trips",
    ],
)
def test_web_pages(page):
    response = client.get(page)
    assert response.status_code == 200
    assert 'id="main"' in response.text
    assert "/assets/app.js" in response.text


def test_public_information_pages_removed_but_individual_attribution_remains():
    for path in ("/about", "/photo-credits"):
        response = client.get(path, follow_redirects=False)
        assert response.status_code == 307
        assert response.headers["location"] == "/"
    html = client.get("/").text
    assert 'href="/about"' not in html
    assert 'href="/photo-credits"' not in html
    assert "How it works" not in html
    app_js = client.get("/assets/app.js").text
    assert "How VoyageGraph works" not in app_js
    assert "Provider configuration" not in app_js
    assert "function photoCreditsPage()" not in app_js
    assert "function openPhotoInfo(id)" in app_js
    assert 'aria-label="About this photo"' in app_js
    assert "Wikimedia Commons" in app_js
    assert "d.licenseUrl" in app_js
    assert "dialog.showModal()" in app_js
    assert "credit.dataset.photoInfo = slide.asset" in client.get("/assets/home-motion.js").text
    for forbidden in ("Groq key required", "Set OSRM_BASE_URL", "LangGraph + MCP"):
        assert forbidden not in app_js
    assert client.get("/api/health").status_code == 200


def test_frontend_assets_have_build_version_and_revalidation():
    response = client.get("/")
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert f"/assets/app.js?v={web_app.ASSET_VERSION}" in response.text
    assert f"/assets/styles.css?v={web_app.ASSET_VERSION}" in response.text
    assert "__ASSET_VERSION__" not in response.text
    for name in (
        "app.js",
        "home-motion.js",
        "budget.js",
        "map-planner.js",
        "google-maps.js",
        "vendor/leaflet/leaflet.js",
        "vendor/leaflet/leaflet.css",
        "styles.css",
        "destinations.json",
        "hero-photos.json",
    ):
        asset = client.get(f"/assets/{name}?v={web_app.ASSET_VERSION}")
        assert asset.status_code == 200
        assert "no-cache" in asset.headers["cache-control"]


def test_home_motion_module_and_featured_photos():
    from pathlib import Path

    response = client.get("/assets/home-motion.js")
    assert response.status_code == 200
    assert "initHero" in response.text
    assert "initDestinationSuggestions" in response.text
    assert "initHomeReveal" in response.text
    assert "prefers-reduced-motion" in response.text
    app_js = client.get("/assets/app.js").text
    assert "new URL('./home-motion.js', import.meta.url)" in app_js
    assert "await import(motionUrl.href)" in app_js
    assert "schedule(initialDuration)" in response.text
    assert "const initialDuration = 2000" in response.text
    assert "schedule(advance() ? duration : 150)" in response.text
    assert "const duration = 3000" in response.text
    assert "const fadeDuration = 2000" in response.text
    assert "[{ opacity: 0 }, { opacity: 1 }]" in response.text
    assert "easing: 'cubic-bezier(.42,0,.58,1)'" in response.text
    assert "await img.decode()" in response.text
    assert "layers.length !== 2" in response.text
    assert "data-hero-prev" not in app_js
    assert "data-hero-next" not in app_js
    assert "data-hero-pause" not in app_js
    assert "data-hero-dot" not in app_js
    extras = client.get("/assets/hero-photos.json").json()
    assert len(extras) == 3
    for photo in extras:
        assert photo["destination"] in web_app.DESTINATIONS
        assert photo["credit"] and photo["licenseUrl"]
        assert client.get(f"/assets/photos/{photo['id']}.jpg").content.startswith(b"\xff\xd8")
    for slug in ("vietnam", "switzerland", "london", "maldives", "jaipur", "bali"):
        assert slug in web_app.DESTINATIONS
        assert (Path(web_app.WEB) / "assets" / "photos" / f"{slug}.jpg").is_file()


@pytest.mark.parametrize("photo", sorted(web_app.DESTINATIONS))
def test_real_photos_served(photo):
    response = client.get(f"/assets/photos/{photo}.jpg")
    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.content.startswith(b"\xff\xd8")


@pytest.mark.parametrize("slug", sorted(web_app.DESTINATIONS))
def test_all_catalog_destination_routes(slug):
    assert client.get(f"/destinations/{slug}").status_code == 200


def test_destination_catalog_consistent_and_credited():
    items = client.get("/assets/destinations.json").json()
    assert len(items) == len({d["id"] for d in items}) == len(web_app.DESTINATIONS)
    assert len(items) >= 18
    assert {d["id"] for d in items} == web_app.DESTINATIONS
    for d in items:
        assert (
            d["credit"] and d["file"] and d["licenseUrl"].startswith("https://creativecommons.org/")
        )
        assert d["theme"] in d["themes"]
        assert d["type"] in {"Domestic", "International"}
    for theme in ("Nature", "Culture", "Beaches"):
        assert sum(theme in d["themes"] for d in items) >= 4


def test_unknown_routes_and_assets():
    assert client.get("/destinations/nonexistent").status_code == 404
    assert client.get("/no-such-page").status_code == 404
    assert client.get("/assets/no-such-file").status_code == 404


def test_health_hides_credentials(monkeypatch):
    monkeypatch.setenv("SERPAPI_API_KEY", "test-private-key")
    monkeypatch.setenv("GROQ_API_KEY", "your_groq_api_key")
    response = client.get("/api/health")
    assert response.json()["providers"]["serpapi"]
    assert not response.json()["providers"]["groq"]
    assert "test-private-key" not in response.text


def test_readiness_checks_persistent_store(monkeypatch, tmp_path):
    db = tmp_path / "data" / "studio.sqlite3"
    monkeypatch.setenv("VOYAGEGRAPH_DB_PATH", str(db))
    response = client.get("/api/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready"}
    assert response.headers["cache-control"] == "no-store"
    assert db.is_file()


def test_readiness_failure_is_neutral(monkeypatch, tmp_path):
    directory = tmp_path / "protected-db"
    directory.mkdir()
    # SQLite cannot open a directory as a database.
    monkeypatch.setenv("VOYAGEGRAPH_DB_PATH", str(directory))
    response = client.get("/api/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready"}
    assert str(directory) not in response.text


def test_trip_planner_routes_and_partial_data(monkeypatch):
    async def fake_fetch(tasks, **kwargs):
        return [
            {
                "agent": t.agent,
                "tool": t.tool,
                "arguments": t.arguments,
                "status": "error" if t.agent == "Weather" else "success",
                "result": {"error": "Provider unavailable"} if t.agent == "Weather" else {},
                "elapsed_seconds": 0.1,
            }
            for t in tasks
        ]

    monkeypatch.setattr(web_app, "fetch_evidence", fake_fetch)
    start = date.today() + timedelta(days=2)
    result = client.post(
        "/api/plan",
        json={
            "origin": "Indore",
            "destination": "Jaipur",
            "departure": str(start),
            "return_date": str(start + timedelta(days=3)),
            "include_route": True,
        },
    )
    assert result.status_code == 200
    data = result.json()
    assert data["partial"]
    assert data["budget"]["target_paise"] == 8_000_000
    assert data["budget"]["reserve_paise"] == 800_000
    assert data["budget"]["missing_searches"] == ["outbound", "return", "stays"]
    assert len(data["evidence"]) == 9
    outbound = next(item for item in data["evidence"] if item["agent"] == "Outbound")
    inbound = next(item for item in data["evidence"] if item["agent"] == "Return")
    assert outbound["arguments"]["origin"] == inbound["arguments"]["destination"]
    assert outbound["arguments"]["destination"] == inbound["arguments"]["origin"]
    assert any(item["tool"] == "get_driving_route" for item in data["evidence"])


@pytest.mark.parametrize(
    ("kind", "tool"),
    [
        ("flights", "search_flights"),
        ("stays", "search_hotels"),
        ("weather", "get_weather_forecast"),
        ("experiences", "search_local_places"),
        ("routes", "get_driving_route"),
    ],
)
def test_search_routes_call_allowed_mcp_tools(monkeypatch, kind, tool):
    async def fake_fetch(tasks, **kwargs):
        return [{"tool": task.tool, "arguments": task.arguments} for task in tasks]

    monkeypatch.setattr(web_app, "fetch_evidence", fake_fetch)
    departure = date.today() + timedelta(days=2)
    result = client.post(
        f"/api/search/{kind}",
        json={
            "origin": "Indore",
            "destination": "Jaipur",
            "departure": str(departure),
            "return_date": str(departure + timedelta(days=3)),
        },
    )
    assert result.status_code == 200
    assert result.json()["evidence"][0]["tool"] == tool


def test_reject_invalid_inputs():
    assert client.post("/api/search/weather", json={"destination": ""}).status_code == 422
    assert client.post("/api/search/unknown", json={"destination": "Goa"}).status_code == 404
    assert (
        client.post("/api/search/routes", json={"origin": "Goa", "destination": "goa"}).status_code
        == 422
    )
    assert client.post("/api/search/stays", json={"destination": "Goa"}).status_code == 422
