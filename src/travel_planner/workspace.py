"""Structured trip workflow: dedicated LangGraph agents call a shared MCP server."""

from __future__ import annotations

import asyncio
import operator
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date
from typing import Annotated, Any, TypedDict

from fastmcp import Client
from langgraph.graph import END, START, StateGraph

from .agent import _extract_tool_result
from .config import Settings, provider_transport
from .itinerary import synthesize_itinerary as synthesize_itinerary
from .map_routes import road_search_available


@dataclass(frozen=True)
class TripBrief:
    origin: str
    destination: str
    departure: date
    return_date: date
    travelers: int = 2
    budget_inr: int = 80_000
    reserve_percent: int = 10
    interests: str = "Nature, local food"
    pace: str = "Balanced"
    notes: str = ""
    include_route: bool = False

    @property
    def days(self) -> int:
        return (self.return_date - self.departure).days + 1

    def validate(self) -> None:
        if not self.origin.strip() or not self.destination.strip():
            raise ValueError("Enter both cities.")
        if self.origin.strip().casefold() == self.destination.strip().casefold():
            raise ValueError("Choose different origin and destination cities.")
        if self.departure < date.today() or not 2 <= self.days <= 30:
            raise ValueError("Choose a future trip lasting 2–30 days.")
        if not 1 <= self.travelers <= 9 or not 1 <= self.budget_inr <= 10_000_000:
            raise ValueError("Choose 1–9 travelers and a positive budget up to ₹1 crore.")
        if not 0 <= self.reserve_percent <= 50:
            raise ValueError("Choose an emergency reserve between 0 and 50 percent.")
        if any(len(city) > 120 for city in (self.origin, self.destination)):
            raise ValueError("City names must be under 120 characters.")
        if len(self.interests) > 250 or len(self.notes) > 1000:
            raise ValueError("Please shorten your preferences.")

    def query(self) -> str:
        return (
            f"{self.origin} to {self.destination}, {self.departure} to {self.return_date}, "
            f"{self.travelers} adults, total budget INR {self.budget_inr}, reserve {self.reserve_percent}%, "
            f"interests: {self.interests}, pace: {self.pace}. Preferences: {self.notes}"
        )


@dataclass(frozen=True)
class Task:
    agent: str
    tool: str
    arguments: dict[str, Any]


def trip_tasks(brief: TripBrief) -> list[Task]:
    """Deterministic tool routing from validated fields, without model guesswork."""
    brief.validate()
    start, end = brief.departure.isoformat(), brief.return_date.isoformat()
    tasks = [
        Task(
            "Outbound",
            "search_flights",
            {
                "origin": brief.origin,
                "destination": brief.destination,
                "departure_date": start,
                "adults": brief.travelers,
            },
        ),
        Task(
            "Return",
            "search_flights",
            {
                "origin": brief.destination,
                "destination": brief.origin,
                "departure_date": end,
                "adults": brief.travelers,
            },
        ),
        Task(
            "Stays",
            "search_hotels",
            {
                "destination": brief.destination,
                "check_in_date": start,
                "check_out_date": end,
                "adults": brief.travelers,
            },
        ),
        Task(
            "Weather",
            "get_weather_forecast",
            {
                "city": brief.destination,
                "start_date": start,
                "end_date": end,
            },
        ),
        Task(
            "Discovery",
            "search_destination_guides",
            {
                "query": (
                    f"Travel guide for {brief.destination}: {brief.interests}. "
                    f"Travel dates {start} to {end}. Attractions, opening hours, tickets and local transport."
                ),
            },
        ),
        Task(
            "Itinerary",
            "create_itinerary",
            {
                "destination": brief.destination,
                "days": brief.days,
                "interests": brief.interests,
            },
        ),
        Task(
            "Budget",
            "build_smart_trip_budget",
            {
                "days": brief.days,
                "travelers": brief.travelers,
                "budget_inr": brief.budget_inr,
                "reserve_percent": brief.reserve_percent,
            },
        ),
        Task(
            "Places",
            "search_local_places",
            {
                "destination": brief.destination,
                "category": "attractions",
            },
        ),
    ]
    if brief.include_route:
        tasks.append(
            Task(
                "Route",
                "get_driving_route",
                {
                    "origin": brief.origin,
                    "destination": brief.destination,
                },
            )
        )
    return tasks


class WorkspaceState(TypedDict):
    evidence: Annotated[list[dict[str, Any]], operator.add]


async def execute_task(client: Any, task: Task, timeout: float) -> dict[str, Any]:
    """A single agent, isolated so one provider failure can't erase other results."""
    started = time.monotonic()
    status = "error"
    try:
        async with asyncio.timeout(timeout):
            raw = await client.call_tool(task.tool, task.arguments)
            data = _extract_tool_result(raw)
        if not isinstance(data, dict):
            data = {"error": "Unexpected provider response."}
        if not data.get("error") and not getattr(raw, "is_error", False):
            status = "success"
    except TimeoutError:
        data = {
            "error": "Provider timed out. No data verified.",
            "resolution": "Retry this search from Travel tools.",
        }
    except Exception:
        data = {"error": "MCP call unavailable. No data verified."}
    return {
        **asdict(task),
        "status": status,
        "result": data,
        "elapsed_seconds": round(time.monotonic() - started, 2),
    }


async def run_tasks(
    tasks: list[Task],
    client: Any,
    timeout: float = 25,
    *,
    on_result: Callable[[dict], None] | None = None,
) -> list[dict]:
    """Fan out named graph nodes; reducer collects independent evidence."""
    if not tasks:
        return []
    graph = StateGraph(WorkspaceState)
    pricing_agents = {"Outbound", "Return", "Stays"}
    budget_tasks = [task for task in tasks if task.tool == "build_smart_trip_budget"]
    independent = [task for task in tasks if task.tool != "build_smart_trip_budget"]
    pricing_pending = sum(task.agent in pricing_agents for task in independent)
    pricing_results: list[dict] = []
    pricing_ready = asyncio.Event()
    if not pricing_pending:
        pricing_ready.set()

    def make_node(task: Task):
        async def node(state: WorkspaceState) -> WorkspaceState:
            nonlocal pricing_pending
            result = await execute_task(client, task, timeout)
            if on_result:
                on_result(result)
            if task.agent in pricing_agents:
                pricing_results.append(result)
                pricing_pending -= 1
                if pricing_pending == 0:
                    pricing_ready.set()
            return {"evidence": [result]}

        return node

    names = []
    for index, task in enumerate(independent):
        name = f"agent_{index}"
        names.append(name)
        graph.add_node(name, make_node(task))
        graph.add_edge(START, name)

    async def search():
        if not names:
            return []
        graph.add_edge(names, END)
        return (await graph.compile().ainvoke({"evidence": []}))["evidence"]

    async def reconcile():
        # The budget depends only on price searches, not the slower weather,
        # discovery or optional road checks. Keep its calculation in MCP.
        if not budget_tasks:
            return []
        await pricing_ready.wait()
        results = []
        for task in budget_tasks:
            result = await execute_task(
                client,
                Task(task.agent, task.tool, {**task.arguments, "evidence": list(pricing_results)}),
                min(timeout, 5),
            )
            result["arguments"] = task.arguments
            if on_result:
                on_result(result)
            results.append(result)
        return results

    async with asyncio.TaskGroup() as group:
        searches = group.create_task(search())
        budgets = group.create_task(reconcile())
    return searches.result() + budgets.result()


async def fetch_evidence(
    tasks: list[Task],
    *,
    session_timeout: float = 50,
    task_timeout: float = 25,
    request_timeout_seconds: int | None = None,
) -> list[dict]:
    """A bounded MCP session; completed agent data survives a session deadline."""
    settings = Settings.from_env()
    skipped = []
    active = []
    for task in tasks:
        key = (
            "OSRM_BASE_URL"
            if task.tool == "get_driving_route" and not road_search_available()
            else "SERPAPI_API_KEY"
            if task.tool in {"search_flights", "search_hotels", "search_local_places"}
            and not settings.serpapi_api_key
            else "TAVILY_API_KEY"
            if task.tool == "search_destination_guides" and not settings.tavily_api_key
            else None
        )
        if key:
            skipped.append(
                {
                    **asdict(task),
                    "status": "skipped",
                    "elapsed_seconds": 0,
                    "optional": key == "OSRM_BASE_URL",
                    "result": {
                        "error": f"{key} is not configured.",
                        "resolution": f"Set {key} in the server .env and restart."
                        if key != "OSRM_BASE_URL"
                        else "Configure an authorized OSRM endpoint or an existing SerpApi key for driving search.",
                    },
                }
            )
        else:
            active.append(task)
    if not active:
        return skipped
    completed: list[dict] = []
    started = time.monotonic()
    try:
        async with asyncio.timeout(session_timeout):
            transport = (
                provider_transport(settings, request_timeout_seconds=request_timeout_seconds)
                if request_timeout_seconds is not None
                else provider_transport(settings)
            )
            async with Client(transport) as client:
                results = await run_tasks(
                    active, client, timeout=task_timeout, on_result=completed.append
                )
        return skipped + results
    except Exception as exc:
        timed_out = isinstance(exc, TimeoutError)
        elapsed = round(time.monotonic() - started, 2)
        missing = []
        for task in active:
            if any(
                row["agent"] == task.agent
                and row["tool"] == task.tool
                and row["arguments"] == task.arguments
                for row in completed
            ):
                continue
            missing.append(
                {
                    **asdict(task),
                    "status": "error",
                    "elapsed_seconds": elapsed,
                    "result": {
                        "error": "Provider timed out. No data verified."
                        if timed_out
                        else "MCP server could not complete the session.",
                        "resolution": "Retry this individual search from Travel tools."
                        if timed_out
                        else "Check the server connection and retry.",
                    },
                }
            )
        return skipped + completed + missing


def fetch_evidence_sync(tasks: list[Task]) -> list[dict]:
    return asyncio.run(fetch_evidence(tasks))
