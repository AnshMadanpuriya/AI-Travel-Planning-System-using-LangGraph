from __future__ import annotations

import asyncio
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastmcp import Client

import mcp_server
from travel_planner.workspace import Task, TripBrief, run_tasks, trip_tasks


def brief(**kwargs):
    departure = date.today() + timedelta(days=1)
    values = {
        "origin": "Indore",
        "destination": "Goa",
        "departure": departure,
        "return_date": departure + timedelta(days=4),
        "travelers": 2,
    }
    return TripBrief(**(values | kwargs))


def test_trip_router_has_reversed_return_and_exact_dates():
    tasks = trip_tasks(brief())
    by_agent = {task.agent: task for task in tasks}
    assert len(tasks) == 8
    assert by_agent["Return"].arguments["origin"] == "Goa"
    assert by_agent["Return"].arguments["destination"] == "Indore"
    assert (
        by_agent["Stays"].arguments["check_out_date"]
        == by_agent["Return"].arguments["departure_date"]
    )
    assert by_agent["Budget"].tool == "build_smart_trip_budget"
    assert by_agent["Budget"].arguments["budget_inr"] == 80_000
    assert by_agent["Budget"].arguments["reserve_percent"] == 10
    assert "Route" not in by_agent
    assert trip_tasks(brief(include_route=True))[-1].tool == "get_driving_route"


def test_invalid_dates_and_same_city():
    with pytest.raises(ValueError, match="different"):
        trip_tasks(brief(destination="Indore"))
    with pytest.raises(ValueError, match="future"):
        trip_tasks(brief(return_date=date.today()))


def test_graph_preserves_success_on_provider_failure():
    class FakeClient:
        async def call_tool(self, name, args):
            if name == "bad":
                raise RuntimeError("private error")
            if name == "slow":
                await asyncio.sleep(1)
            return SimpleNamespace(data={"source": "test"}, is_error=False)

    tasks = [Task("Good", "good", {}), Task("Bad", "bad", {}), Task("Slow", "slow", {})]
    result = asyncio.run(run_tasks(tasks, FakeClient(), timeout=0.05))
    by_agent = {item["agent"]: item for item in result}
    assert by_agent["Good"]["status"] == "success"
    assert by_agent["Bad"]["status"] == "error"
    assert "private error" not in str(result)
    assert "timed out" in by_agent["Slow"]["result"]["error"]


def test_graph_through_real_mcp_transport():
    async def run():
        async with Client(mcp_server.mcp) as client:
            return await run_tasks(
                [
                    Task(
                        "Budget",
                        "calculate_trip_budget",
                        {"days": 3, "travelers": 2, "daily_budget_per_person_inr": 1000},
                    ),
                    Task("Itinerary", "create_itinerary", {"destination": "Goa", "days": 3}),
                ],
                client,
            )

    evidence = {item["agent"]: item for item in asyncio.run(run())}
    assert evidence["Budget"]["result"]["on_trip_budget_inr"] == 6000
    assert len(evidence["Itinerary"]["result"]["itinerary"]) == 3


def test_route_requires_config(monkeypatch):
    monkeypatch.delenv("OSRM_BASE_URL", raising=False)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    assert mcp_server.driving_route_data("Indore", "Goa")["error_code"] == "not_configured"


def test_route_normalizes_provider_response(monkeypatch):
    monkeypatch.setenv("OSRM_BASE_URL", "https://routing.example.test")
    monkeypatch.setattr(
        mcp_server,
        "_geocode_city",
        lambda city: {"name": city, "latitude": 22 if city == "Indore" else 23, "longitude": 75},
    )
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda url, params, **kwargs: {
            "code": "Ok",
            "routes": [{"distance": 123400, "duration": 7200}],
        },
    )
    result = mcp_server.driving_route_data("Indore", "Bhopal")
    assert result["distance_km"] == 123.4
    assert result["duration_minutes"] == 120


def test_local_places_normalizes_provider_response(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_serpapi_request",
        lambda params: {
            "local_results": [
                {
                    "title": "Museum",
                    "rating": 4.5,
                    "gps_coordinates": {"latitude": 22, "longitude": 75},
                }
            ]
        },
    )
    result = mcp_server.local_places_data("Indore", "museums")
    assert result["places"][0]["name"] == "Museum"
    assert result["places"][0]["rating"] == 4.5
    assert "error" in mcp_server.local_places_data("Indore", "invalid")
