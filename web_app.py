"""Same-origin FastAPI web application for the VoyageGraph MCP planner."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
from dataclasses import asdict
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from travel_planner.agent import plan_trip
from travel_planner.config import Settings
from travel_planner.itinerary import build_itinerary_cards
from travel_planner.workspace import (
    Task,
    TripBrief,
    fetch_evidence,
    synthesize_itinerary,
    trip_tasks,
)

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
app = FastAPI(title="VoyageGraph Travel API", version="2.1")
# Version the entrypoint, imported modules and catalogue together so browsers
# cannot combine a stale UI with a newer slideshow controller after git pull.
_asset_hash = hashlib.sha256()
for _asset in (
    "index.html",
    "assets/app.js",
    "assets/home-motion.js",
    "assets/styles.css",
    "assets/destinations.json",
    "assets/hero-photos.json",
):
    _asset_hash.update((WEB / _asset).read_bytes())
ASSET_VERSION = _asset_hash.hexdigest()[:16]


class VersionedStaticFiles(StaticFiles):
    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if Path(path).suffix.lower() in {".js", ".css", ".json"}:
            response.headers["Cache-Control"] = "no-cache, must-revalidate"
        return response


app.mount("/assets", VersionedStaticFiles(directory=WEB / "assets"), name="assets")


def render_page():
    html = (WEB / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(
        html.replace("__ASSET_VERSION__", ASSET_VERSION),
        headers={"Cache-Control": "no-store, max-age=0"},
    )


# Local development concurrency guard. Deploy behind authenticated, rate-limited ingress.
provider_slots = asyncio.Semaphore(3)

DESTINATIONS = {
    item["id"]
    for item in json.loads((WEB / "assets" / "destinations.json").read_text(encoding="utf-8"))
}
PAGES = {
    "",
    "destinations",
    "plan",
    "flights",
    "stays",
    "experiences",
    "weather",
    "routes",
    "trips",
}


class PlanRequest(BaseModel):
    origin: str = Field(min_length=1, max_length=120)
    destination: str = Field(min_length=1, max_length=120)
    departure: date
    return_date: date
    travelers: int = Field(default=2, ge=1, le=9)
    budget_inr: int = Field(default=80_000, ge=1000, le=10_000_000)
    interests: str = Field(default="Nature, local food", max_length=250)
    pace: Literal["Balanced", "Relaxed", "Active"] = "Balanced"
    notes: str = Field(default="", max_length=1000)
    include_route: bool = False
    ai_draft: bool = False


class SearchRequest(BaseModel):
    origin: str = Field(default="", max_length=120)
    destination: str = Field(min_length=1, max_length=120)
    departure: date | None = None
    return_date: date | None = None
    travelers: int = Field(default=2, ge=1, le=9)
    max_price: int = Field(default=0, ge=0, le=10_000_000)
    category: Literal["attractions", "restaurants", "parks", "museums"] = "attractions"


class RefineRequest(BaseModel):
    brief: str = Field(min_length=1, max_length=2500)
    question: str = Field(min_length=1, max_length=600)


@app.get("/api/health")
async def health():
    settings = Settings.from_env()
    return {
        "status": "ok",
        "providers": {
            "groq": bool(settings.groq_api_key),
            "serpapi": bool(settings.serpapi_api_key),
            "tavily": bool(settings.tavily_api_key),
            "weather": True,
            "osrm": bool(os.getenv("OSRM_BASE_URL")),
        },
        "note": "Configuration only, not a provider connectivity check.",
    }


@app.post("/api/plan")
async def create_plan(payload: PlanRequest):
    brief = TripBrief(**payload.model_dump(exclude={"ai_draft"}))
    try:
        tasks = trip_tasks(brief)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    async with provider_slots:
        evidence = await fetch_evidence(tasks)
        draft, draft_error = build_itinerary_cards(brief, evidence), None
        if payload.ai_draft:
            try:
                draft = await synthesize_itinerary(brief, evidence)
            except Exception:
                draft_error = "AI personalization unavailable. Your complete suggested itinerary is shown instead."
    return {
        "brief": asdict(brief),
        "evidence": evidence,
        "draft": draft,
        "draft_error": draft_error,
        "partial": any(
            item["status"] != "success" and not item.get("optional") for item in evidence
        ),
    }


def require_dates(payload: SearchRequest, *, round_trip: bool = False):
    if not payload.departure or payload.departure < date.today():
        raise HTTPException(422, "Choose a departure or check-in date in the future.")
    if round_trip and (not payload.return_date or payload.return_date <= payload.departure):
        raise HTTPException(422, "Choose a check-out date after check-in.")


def search_tasks(kind: str, p: SearchRequest) -> list[Task]:
    destination, origin = p.destination.strip(), p.origin.strip()
    if not destination:
        raise HTTPException(422, "Enter a destination.")
    if kind in {"flights", "routes"} and (
        not origin or origin.casefold() == destination.casefold()
    ):
        raise HTTPException(422, "Choose different origin and destination cities.")
    if kind == "flights":
        require_dates(p)
        return [
            Task(
                "Flights",
                "search_flights",
                {
                    "origin": origin,
                    "destination": destination,
                    "departure_date": str(p.departure),
                    "adults": p.travelers,
                    "max_price_inr": p.max_price,
                },
            )
        ]
    if kind == "stays":
        require_dates(p, round_trip=True)
        return [
            Task(
                "Stays",
                "search_hotels",
                {
                    "destination": destination,
                    "check_in_date": str(p.departure),
                    "check_out_date": str(p.return_date),
                    "adults": p.travelers,
                    "max_price_per_night_inr": p.max_price,
                },
            )
        ]
    if kind == "experiences":
        return [
            Task(
                "Places",
                "search_local_places",
                {"destination": destination, "category": p.category},
            ),
            Task(
                "Discovery",
                "search_destination_guides",
                {"query": f"{p.category} in {destination}: visitor information"},
            ),
        ]
    if kind == "weather":
        return [Task("Weather", "get_weather_forecast", {"city": destination})]
    if kind == "routes":
        return [Task("Route", "get_driving_route", {"origin": origin, "destination": destination})]
    raise HTTPException(404, "Unknown search type.")


@app.post("/api/search/{kind}")
async def search(kind: str, payload: SearchRequest):
    tasks = search_tasks(kind, payload)
    async with provider_slots:
        return {"evidence": await fetch_evidence(tasks)}


@app.post("/api/refine")
async def refine(payload: RefineRequest):
    if not Settings.from_env().groq_api_key:
        raise HTTPException(503, "Configure GROQ_API_KEY for AI refinement.")
    async with provider_slots:
        try:
            result = await plan_trip(
                payload.question, history=[{"role": "user", "content": payload.brief}]
            )
        except Exception as error:
            raise HTTPException(503, "AI refinement unavailable.") from error
    return asdict(result)


@app.get("/", include_in_schema=False)
async def home():
    return render_page()


@app.get("/destinations/{slug}", include_in_schema=False)
async def destination_page(slug: str):
    if slug not in DESTINATIONS:
        raise HTTPException(404, "Unknown destination.")
    return render_page()


@app.get("/about", include_in_schema=False)
@app.get("/photo-credits", include_in_schema=False)
async def legacy_information_pages():
    return RedirectResponse("/", status_code=307)


@app.get("/{page}", include_in_schema=False)
async def page_view(page: str):
    if page not in PAGES:
        raise HTTPException(404, "Page not found.")
    return render_page()
