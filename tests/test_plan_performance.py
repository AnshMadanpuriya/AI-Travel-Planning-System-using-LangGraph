"""Regression tests for fast trip generation and independent provider deadlines."""

from __future__ import annotations

import asyncio
import threading
import time
from collections import Counter
from dataclasses import asdict, replace
from datetime import date, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient
from fastmcp import Client

import mcp_server
import web_app
from travel_planner import itinerary, workspace
from travel_planner.config import Settings, provider_transport
from travel_planner.workspace import Task, TripBrief


def trip():
    start = date.today() + timedelta(days=7)
    return TripBrief("Indore", "Bhopal", start, start + timedelta(days=5))


def test_flight_agents_share_concurrent_airport_lookups(monkeypatch):
    # A barrier verifies overlap, not just fast completion. The flight
    # provider is mocked, but both real MCP tool calls run concurrently.
    monkeypatch.setattr(mcp_server, "_location_cache", mcp_server.OrderedDict())
    monkeypatch.setattr(mcp_server, "_location_pending", {})
    lookups = Counter()
    entered = threading.Barrier(2, timeout=2)
    lock = threading.Lock()

    def provider(parameters):
        engine = parameters["engine"]
        if engine == "google_flights_autocomplete":
            city = parameters["q"]
            with lock:
                lookups[city] += 1
            entered.wait()
            return {"suggestions": [{"name": city, "id": {"Indore": "IDR", "Bhopal": "BHO"}[city]}]}
        assert engine == "google_flights"
        return {"best_flights": [], "other_flights": []}

    monkeypatch.setattr(mcp_server, "_serpapi_request", provider)

    async def run():
        async with Client(mcp_server.mcp) as client:
            return await workspace.run_tasks(
                [
                    task
                    for task in workspace.trip_tasks(trip())
                    if task.agent in ("Outbound", "Return")
                ],
                client,
                timeout=5,
            )

    rows = asyncio.run(run())
    assert all(row["status"] == "success" for row in rows), rows
    assert lookups == {"Indore": 1, "Bhopal": 1}


def test_failed_city_lookup_is_not_cached(monkeypatch):
    monkeypatch.setattr(mcp_server, "_location_cache", mcp_server.OrderedDict())
    monkeypatch.setattr(mcp_server, "_location_pending", {})
    calls = []

    def provider(parameters):
        calls.append(parameters)
        if len(calls) == 1:
            return {}
        return {"suggestions": [{"name": "Indore", "id": "IDR"}]}

    monkeypatch.setattr(mcp_server, "_serpapi_request", provider)
    try:
        mcp_server._resolve_flight_location("Indore")
    except ValueError:
        pass
    assert mcp_server._resolve_flight_location("Indore")["search_id"] == "IDR"
    assert mcp_server._resolve_flight_location("indore")["search_id"] == "IDR"
    assert len(calls) == 2


def test_shared_session_deadline_retains_completed_evidence(monkeypatch):
    class FakeClient:
        def __init__(self, transport):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def call_tool(self, tool, args):
            if tool == "slow":
                await asyncio.sleep(10)
            return SimpleNamespace(data={"source": "fixture"}, is_error=False)

    monkeypatch.setattr(workspace, "Client", FakeClient)
    start = time.monotonic()
    result = asyncio.run(
        workspace.fetch_evidence(
            [Task("Fast agent", "fast", {}), Task("Slow agent", "slow", {})],
            session_timeout=0.5,
            task_timeout=10,
        )
    )
    elapsed = time.monotonic() - start
    by_agent = {row["agent"]: row for row in result}
    assert by_agent["Fast agent"]["status"] == "success"
    assert by_agent["Slow agent"]["status"] == "error"
    assert "timed out" in by_agent["Slow agent"]["result"]["error"]
    assert elapsed < 3


def test_trip_timeout_only_overrides_mcp_request_timeout(monkeypatch):
    monkeypatch.setenv("REQUEST_TIMEOUT_SECONDS", "30")
    settings = Settings.from_env()
    short = provider_transport(settings, request_timeout_seconds=8)
    normal = provider_transport(settings)
    assert short.env["REQUEST_TIMEOUT_SECONDS"] == "8"
    assert normal.env["REQUEST_TIMEOUT_SECONDS"] == "30"
    assert settings.request_timeout_seconds == 30


def fixture_evidence(tasks):
    rows = []
    for task in tasks:
        result = {}
        if task.agent == "Places":
            result = {
                "source": "fixture",
                "places": [
                    {"name": "Lake", "coordinates": {"latitude": 23.2, "longitude": 77.4}},
                    {"name": "Museum", "coordinates": {"latitude": 23.3, "longitude": 77.5}},
                ],
            }
        if task.agent == "Weather":
            result = {"error": "Provider timed out. No data verified."}
        rows.append(
            {
                **asdict(task),
                "status": "error" if "error" in result else "success",
                "result": result,
                "elapsed_seconds": 0.1,
            }
        )
    return rows


def request_data(**kwargs):
    brief = trip()
    return {
        **asdict(brief),
        "departure": str(brief.departure),
        "return_date": str(brief.return_date),
        **kwargs,
    }


def test_fast_trip_does_not_invoke_llm_and_preserves_live_search(monkeypatch):
    called = []
    monkeypatch.delenv("OSRM_BASE_URL", raising=False)
    monkeypatch.delenv("OSRM_WALK_BASE_URL", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key")
    monkeypatch.setenv("PLAN_LIVE_TIMEOUT_SECONDS", "18")

    async def fetch(tasks, **timeouts):
        called.extend(task.agent for task in tasks)
        assert timeouts["session_timeout"] == 65
        assert "request_timeout_seconds" not in timeouts
        assert timeouts["task_timeout"] < timeouts["session_timeout"]
        return fixture_evidence(tasks)

    async def no_llm(*args):
        raise AssertionError("Quick plan must not wait for AI")

    monkeypatch.setattr(web_app, "fetch_evidence", fetch)
    monkeypatch.setattr(web_app, "synthesize_itinerary", no_llm)
    result = TestClient(web_app.app).post("/api/plan", json=request_data()).json()
    assert set(called) == {
        "Outbound",
        "Return",
        "Stays",
        "Weather",
        "Discovery",
        "Itinerary",
        "Budget",
        "Places",
    }
    assert len(result["draft"]["days"]) == trip().days
    assert result["draft"]["ai_days"] == 0
    assert result["draft_error"] is None
    assert result["partial"]
    assert result["budget"]["target_paise"] == 8_000_000
    assert result["generation_seconds"] >= 0


def test_optional_ai_and_map_run_concurrently(monkeypatch):
    monkeypatch.setenv("OSRM_BASE_URL", "https://fixture.example/osrm")
    monkeypatch.delenv("OSRM_WALK_BASE_URL", raising=False)
    monkeypatch.setenv("GROQ_API_KEY", "fixture-key")
    map_started = asyncio.Event()
    ai_started = asyncio.Event()
    overlap = []

    async def fetch(tasks, **timeouts):
        if tasks[0].tool == "get_day_route_matrix":
            map_started.set()
            await asyncio.wait_for(ai_started.wait(), 1)
            overlap.append("map")
            return [
                {
                    "status": "success",
                    "result": {"mode": "driving", "durations": [[0, 30], [30, 0]]},
                }
            ]
        return fixture_evidence(tasks)

    async def synthesize(brief, evidence):
        ai_started.set()
        await asyncio.wait_for(map_started.wait(), 1)
        overlap.append("ai")
        return itinerary.build_itinerary_cards(brief, evidence)

    monkeypatch.setattr(web_app, "fetch_evidence", fetch)
    monkeypatch.setattr(web_app, "synthesize_itinerary", synthesize)
    response = TestClient(web_app.app).post("/api/plan", json=request_data(ai_draft=True))
    assert response.status_code == 200
    assert set(overlap) == {"map", "ai"}
    assert "AI personalized 0 of 4" in response.json()["draft_error"]


def test_ai_deadline_keeps_complete_day_cards(monkeypatch):
    import langchain_groq

    settings = replace(Settings.from_env(), groq_api_key="fixture-key", plan_ai_timeout_seconds=0.1)
    monkeypatch.setattr(itinerary.Settings, "from_env", classmethod(lambda cls: settings))

    class SlowModel:
        def __init__(self, **kwargs):
            pass

        async def ainvoke(self, *args, **kwargs):
            await asyncio.sleep(10)

    monkeypatch.setattr(langchain_groq, "ChatGroq", SlowModel)
    started = time.monotonic()
    result = asyncio.run(itinerary.synthesize_itinerary(trip(), []))
    assert time.monotonic() - started < 2
    assert len(result["days"]) == trip().days
    assert result["ai_days"] == 0
    assert result["fallback_days"] == trip().days - 2


def test_budget_runs_before_unrelated_slow_search():
    async def scenario():
        budget_ready = asyncio.Event()

        class ClientFixture:
            async def call_tool(self, name, args):
                if name == "slow_weather":
                    # Old graph waited for Weather before the Budget node.
                    await asyncio.wait_for(budget_ready.wait(), 1)
                    return SimpleNamespace(data={"source": "weather fixture"}, is_error=False)
                if name == "build_smart_trip_budget":
                    assert {r["agent"] for r in args["evidence"]} == {"Outbound", "Return"}
                    budget_ready.set()
                    return SimpleNamespace(data={"version": 1}, is_error=False)
                return SimpleNamespace(data={"source": "price fixture"}, is_error=False)

        return await workspace.run_tasks(
            [
                Task("Outbound", "price", {}),
                Task("Return", "price", {}),
                Task("Weather", "slow_weather", {}),
                Task("Budget", "build_smart_trip_budget", {}),
            ],
            ClientFixture(),
            timeout=3,
        )

    result = asyncio.run(scenario())
    assert all(row["status"] == "success" for row in result), result


def test_london_trip_preserves_budget_when_flights_and_road_fail(monkeypatch):
    monkeypatch.setenv("PLAN_LIVE_TIMEOUT_SECONDS", "18")  # prior low setting
    monkeypatch.delenv("OSRM_BASE_URL", raising=False)
    monkeypatch.delenv("OSRM_WALK_BASE_URL", raising=False)

    async def fetch(tasks, **timeouts):
        assert timeouts["session_timeout"] == 65
        assert timeouts["task_timeout"] >= 55
        assert "request_timeout_seconds" not in timeouts
        rows = fixture_evidence(tasks)
        for row in rows:
            if row["agent"] in {"Outbound", "Return", "Route", "Budget"}:
                row.update(status="error", result={"error": "provider fixture timeout"})
            elif row["agent"] == "Weather":
                row.update(status="success", result={"source": "fixture"})
        return rows

    monkeypatch.setattr(web_app, "fetch_evidence", fetch)
    response = TestClient(web_app.app).post(
        "/api/plan",
        json=request_data(destination="London", include_route=True, budget_inr=800000, travelers=1),
    )
    assert response.status_code == 200
    plan = response.json()
    by_agent = {r["agent"]: r for r in plan["evidence"]}
    assert by_agent["Route"]["optional"]
    assert by_agent["Budget"]["status"] == "success"
    assert by_agent["Budget"]["execution"] == "local_fallback"
    assert plan["budget"]["target_paise"] == 80_000_000
    assert "outbound" in plan["budget"]["missing_searches"]
    assert "return" in plan["budget"]["missing_searches"]
    assert by_agent["Outbound"]["status"] == "error"  # never fake a live fare
    assert plan["partial"]
    assert len(plan["draft"]["days"]) == trip().days


def test_optional_route_failure_does_not_mark_plan_partial(monkeypatch):
    monkeypatch.delenv("OSRM_BASE_URL", raising=False)
    monkeypatch.delenv("OSRM_WALK_BASE_URL", raising=False)

    async def fetch(tasks, **kwargs):
        rows = fixture_evidence(tasks)
        for row in rows:
            if row["agent"] == "Weather":
                row.update(status="success", result={"source": "fixture"})
            elif row["agent"] == "Route":
                row.update(status="error", result={"error": "HTTP 404"})
        return rows

    monkeypatch.setattr(web_app, "fetch_evidence", fetch)
    response = TestClient(web_app.app).post(
        "/api/plan", json=request_data(destination="London", include_route=True)
    )
    assert response.status_code == 200
    assert response.json()["partial"] is False


def test_preview_is_complete_and_does_not_call_providers(monkeypatch):
    async def never(*args, **kwargs):
        raise AssertionError("Preview must not call MCP or an LLM")

    monkeypatch.setattr(web_app, "fetch_evidence", never)
    monkeypatch.setattr(web_app, "synthesize_itinerary", never)
    client = TestClient(web_app.app)
    response = client.post(
        "/api/plan/preview", json=request_data(destination="London", ai_draft=True)
    )
    assert response.status_code == 200
    data = response.json()
    assert data["preview"] is True
    assert len(data["draft"]["days"]) == trip().days
    assert "evidence" not in data
    assert data["draft"]["ai_days"] == 0
    assert (
        client.post("/api/plan/preview", json=request_data(destination="Indore")).status_code == 422
    )


def test_standalone_flight_retry_uses_reliable_deadline(monkeypatch):
    monkeypatch.setenv("PLAN_LIVE_TIMEOUT_SECONDS", "70")

    async def fetch(tasks, **kwargs):
        assert tasks[0].tool == "search_flights"
        assert kwargs["session_timeout"] == 70
        assert kwargs["task_timeout"] == 62
        assert "request_timeout_seconds" not in kwargs
        return fixture_evidence(tasks)

    monkeypatch.setattr(web_app, "fetch_evidence", fetch)
    response = TestClient(web_app.app).post(
        "/api/search/flights",
        json={
            "origin": "London",
            "destination": "Indore",
            "departure": str(trip().return_date),
            "travelers": 1,
        },
    )
    assert response.status_code == 200
