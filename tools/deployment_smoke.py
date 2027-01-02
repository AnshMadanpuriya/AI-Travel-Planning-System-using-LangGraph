"""Verify a running local application and its real MCP stdio subprocess.

No external provider requests, paid calls, or account writes by default.
The fixture account modes are ONLY for an isolated, disposable CI database.
"""

from __future__ import annotations

import argparse
import asyncio

import httpx
from fastmcp import Client

from travel_planner.config import Settings, provider_transport

BASE_URL = "http://127.0.0.1:8000"
FIXTURE = {"username": "container-smoke-fixture", "password": "DisposableFixtureOnly123!"}
EXPECTED_TOOLS = {
    "search_flights",
    "search_hotels",
    "get_weather_forecast",
    "get_driving_route",
    "get_itinerary_route",
    "search_local_places",
    "calculate_trip_budget",
}


async def check_mcp():
    async with Client(provider_transport(Settings.from_env()), timeout=30) as client:
        tools = {tool.name for tool in await client.list_tools()}
        if not EXPECTED_TOOLS.issubset(tools):
            raise RuntimeError("Required MCP tools are missing")
        result = await client.call_tool(
            "calculate_trip_budget",
            {"days": 3, "travelers": 2, "daily_budget_per_person_inr": 2500},
        )
        data = getattr(result, "data", None) or getattr(result, "structured_content", None)
        if not isinstance(data, dict) or data.get("on_trip_budget_inr") != 15_000:
            raise RuntimeError("MCP budget smoke check failed")


def check_http(fixture_account: str | None):
    with httpx.Client(base_url=BASE_URL, timeout=10, trust_env=False) as client:
        ready = client.get("/api/ready")
        ready.raise_for_status()
        if ready.json() != {"status": "ready"}:
            raise RuntimeError("Application is not ready")
        home = client.get("/")
        home.raise_for_status()
        if "/assets/app.js" not in home.text:
            raise RuntimeError("Web UI is missing")
        client.get("/assets/google-maps.js").raise_for_status()
        if fixture_account:
            response = client.post(f"/api/studio/{fixture_account}", json=FIXTURE)
            response.raise_for_status()
            session = client.get("/api/studio/session")
            session.raise_for_status()
            if (session.json().get("account") or {}).get("username") != FIXTURE["username"]:
                raise RuntimeError("Fixture account session was not established")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--fixture-account",
        choices=("register", "login"),
        help="Only on an isolated disposable CI database with local HTTP cookies.",
    )
    args = parser.parse_args()
    check_http(args.fixture_account)
    asyncio.run(check_mcp())
    print("PASS: frontend, database readiness, real MCP subprocess and local budget tool")
    if args.fixture_account:
        print(f"PASS: disposable fixture account {args.fixture_account}")


if __name__ == "__main__":
    main()
