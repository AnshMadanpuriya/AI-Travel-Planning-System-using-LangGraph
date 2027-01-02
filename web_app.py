"""Same-origin FastAPI web application for the VoyageGraph MCP planner."""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sqlite3
import time
from dataclasses import asdict
from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from travel_planner.agent import plan_trip
from travel_planner.budget import build_smart_budget, decimal_number
from travel_planner.config import Settings
from travel_planner.itinerary import available_places, build_itinerary_cards
from travel_planner.map_planner import map_plan, matrix_points
from travel_planner.map_routes import road_search_available, route_modes
from travel_planner.studio import database
from travel_planner.studio import router as studio_router
from travel_planner.workspace import (
    Task,
    TripBrief,
    fetch_evidence,
    synthesize_itinerary,
    trip_tasks,
)

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
app = FastAPI(title="VoyageGraph Travel API", version="2.2")
app.include_router(studio_router)
logger = logging.getLogger("uvicorn.error")


@app.exception_handler(RequestValidationError)
async def redact_studio_payload(request: Request, exc: RequestValidationError):
    if request.url.path.startswith("/api/studio"):
        # Never echo Pydantic's raw input or context: it may contain credentials.
        if request.url.path in {"/api/studio/register", "/api/studio/login"}:
            registration = request.url.path.endswith("/register")
            fields = {}
            for error in exc.errors():
                location = error.get("loc") or ()
                field = location[-1] if location else None
                if field == "username":
                    fields["username"] = (
                        "Use a username of 3–32 letters, numbers, dots, underscores or hyphens, "
                        "or a valid email address."
                    )
                elif field == "password":
                    if registration:
                        fields["password"] = (
                            "Choose a password with 12–128 characters. It cannot be blank."
                        )
                    else:
                        fields["password"] = "Enter your password (up to 128 characters)."
            return JSONResponse(
                status_code=422,
                content={
                    "detail": "Check the highlighted account fields."
                    if fields
                    else "Enter your username or email and password, then try again.",
                    "fields": fields,
                },
            )
        return JSONResponse(
            status_code=422,
            content={"detail": "Invalid trip or share request. Check the required fields."},
        )
    return await request_validation_exception_handler(request, exc)


@app.middleware("http")
async def secure_studio_responses(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.url.path.startswith("/api/studio"):
        response.headers["Cache-Control"] = "no-store"
    if response.headers.get("content-type", "").startswith(
        "text/html"
    ) and request.url.path not in {"/docs", "/redoc"}:
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' https: data: blob:; font-src 'self'; connect-src 'self'; "
            "worker-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'"
        )
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


# Version the entrypoint, imported modules and catalogue together so browsers
# cannot combine a stale UI with a newer slideshow controller after git pull.
_asset_hash = hashlib.sha256()
for _asset in (
    "index.html",
    "assets/app.js",
    "assets/home-motion.js",
    "assets/budget.js",
    "assets/map-planner.js",
    "assets/google-maps.js",
    "assets/studio.js",
    "assets/travel-results.js",
    "assets/trip-editor.js",
    "assets/trip-pdf.js",
    "assets/vendor/pdf/jspdf.umd.min.js",
    "assets/vendor/pdf/VoyageGraphPDFSans.ttf",
    "service-worker.js",
    "assets/vendor/leaflet/leaflet.js",
    "assets/vendor/leaflet/leaflet.css",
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
    "share",
}


class PlanRequest(BaseModel):
    origin: str = Field(min_length=1, max_length=120)
    destination: str = Field(min_length=1, max_length=120)
    departure: date
    return_date: date
    travelers: int = Field(default=2, ge=1, le=9)
    budget_inr: int = Field(default=80_000, ge=1000, le=10_000_000)
    reserve_percent: int = Field(default=10, ge=0, le=50)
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


class CurrencyRequest(BaseModel):
    amount: Decimal = Field(gt=0, le=1_000_000_000, decimal_places=2)
    base: str = Field(pattern=r"^[A-Z]{3}$")
    quote: str = Field(default="INR", pattern=r"^[A-Z]{3}$")
    rate_date: date | None = None


@app.post("/api/budget/convert")
async def convert_currency(payload: CurrencyRequest):
    if payload.rate_date and payload.rate_date > date.today():
        raise HTTPException(422, "Choose a date no later than today.")
    if payload.base == payload.quote:
        result = {
            "base": payload.base,
            "quote": payload.quote,
            "rate": "1",
            "rate_date": str(payload.rate_date or date.today()),
            "checked_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "source": "Same-currency conversion",
        }
    else:
        async with provider_slots:
            evidence = await fetch_evidence(
                [
                    Task(
                        "Currency",
                        "get_exchange_rate",
                        {
                            "base": payload.base,
                            "quote": payload.quote,
                            "rate_date": str(payload.rate_date) if payload.rate_date else "",
                        },
                    )
                ]
            )
        item = evidence[0] if evidence else {}
        if item.get("status") != "success":
            raise HTTPException(
                503, "Exchange rate unavailable. Retry or record the amount in its known INR value."
            )
        result = item.get("result") or {}
    rate = decimal_number(result.get("rate"))
    if (
        rate is None
        or not 0 < rate <= 1_000_000_000
        or result.get("base") != payload.base
        or result.get("quote") != payload.quote
        or not result.get("rate_date")
        or not result.get("checked_at_utc")
    ):
        raise HTTPException(503, "A valid reference exchange rate could not be retrieved.")
    converted = (payload.amount * rate).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if converted > Decimal("1000000000000"):
        raise HTTPException(422, "Converted amount is too large.")
    return {
        **result,
        "original_amount": str(payload.amount),
        "converted_amount": str(converted),
        "converted_paise": int(converted * 100) if payload.quote == "INR" else None,
        "note": "Reference rate, not a card or cash exchange quote; fees may differ.",
    }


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
            "osrm": route_modes()["driving"],
            "road_routes": road_search_available(),
        },
        "note": "Configuration only, not a provider connectivity check.",
    }


@app.get("/api/ready")
def readiness():
    # Check the local durable store without calling billed/external APIs.
    # This deliberately says nothing about third-party provider connectivity.
    try:
        with database() as db:
            db.execute("SELECT 1 FROM accounts LIMIT 1").fetchone()
    except (OSError, sqlite3.Error) as error:
        logger.warning("Account store readiness failed (%s)", type(error).__name__)
        return JSONResponse(
            status_code=503,
            content={"status": "not_ready"},
            headers={"Cache-Control": "no-store"},
        )
    return JSONResponse(content={"status": "ready"}, headers={"Cache-Control": "no-store"})


def validated_trip(payload: PlanRequest) -> tuple[TripBrief, list[Task]]:
    brief = TripBrief(**payload.model_dump(exclude={"ai_draft"}))
    try:
        return brief, trip_tasks(brief)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error


@app.post("/api/plan/preview")
async def preview_plan(payload: PlanRequest):
    """Instant suggested schedule, explicitly separate from live provider results."""
    brief, _ = validated_trip(payload)
    return {"draft": build_itinerary_cards(brief, []), "preview": True}


@app.post("/api/plan")
async def create_plan(payload: PlanRequest):
    brief, tasks = validated_trip(payload)
    settings = Settings.from_env()
    async with provider_slots:
        started = time.monotonic()
        live_timeout = settings.plan_live_timeout_seconds
        # Flight search can require both airport autocomplete and fare lookup.
        # Do not shrink the configured HTTP timeout just to finish the UI sooner.
        # The preview endpoint is independent of this bounded provider session.
        evidence = await fetch_evidence(
            tasks,
            session_timeout=live_timeout,
            task_timeout=live_timeout - 8,
        )
        for item in evidence:
            if item.get("tool") == "get_driving_route":
                item["optional"] = True
            if item.get("status") != "success":
                logger.info("Trip search %s: %s", item.get("agent"), item.get("status"))
        live_elapsed = time.monotonic() - started
        draft = build_itinerary_cards(brief, evidence)
        places = available_places(evidence)
        points = matrix_points(places, evidence)
        modes = route_modes()
        optimization_mode = (
            "walking" if modes["walking"] else "driving" if modes["driving"] else None
        )

        async def optimize_map():
            remaining = min(settings.plan_map_timeout_seconds, live_timeout + 2 - live_elapsed)
            if not optimization_mode or not points or brief.days <= 2 or remaining < 1:
                return None
            try:
                async with asyncio.timeout(remaining):
                    extra = await fetch_evidence(
                        [
                            Task(
                                "Map optimization",
                                "get_day_route_matrix",
                                {"mode": optimization_mode, "points": points},
                            )
                        ],
                        session_timeout=remaining,
                        task_timeout=remaining,
                        request_timeout_seconds=5,
                    )
                if extra and extra[0].get("status") == "success":
                    return extra[0].get("result")
            except Exception:
                pass
            # Geographic clustering and on-demand routes remain available.
            return None

        async def personalize():
            if not payload.ai_draft:
                return draft, None
            try:
                enriched = await synthesize_itinerary(brief, evidence)
                if enriched.get("fallback_days", 0):
                    count = enriched.get("ai_days", 0)
                    total = max(0, brief.days - 2)
                    return enriched, (
                        f"AI personalized {count} of {total} sightseeing days. "
                        "The remaining days use the complete suggested itinerary."
                    )
                return enriched, None
            except Exception:
                return (
                    draft,
                    "AI personalization unavailable. Your complete suggested itinerary is shown instead.",
                )

        # Optional map optimization and AI personalization are independent.
        # They should not add their latencies together.
        matrix, (draft, draft_error) = await asyncio.gather(optimize_map(), personalize())
    budget = next(
        (
            item["result"]
            for item in evidence
            if item.get("tool") == "build_smart_trip_budget"
            and item.get("status") == "success"
            and isinstance(item.get("result"), dict)
            and item["result"].get("version") == 1
        ),
        None,
    )
    if budget is None:
        # The dashboard is a real calculation even when its MCP call is late.
        # Reconcile with the provider results that actually arrived; missing
        # prices remain editable allowances, never invented live quotes.
        budget = build_smart_budget(
            brief.budget_inr, brief.reserve_percent, brief.days, brief.travelers, evidence
        )
        task = next(task for task in tasks if task.tool == "build_smart_trip_budget")
        local_budget = {
            **asdict(task),
            "status": "success",
            "execution": "local_fallback",
            "result": {**budget, "source": "Local budget calculation"},
            "elapsed_seconds": 0,
        }
        for index, item in enumerate(evidence):
            if item.get("tool") == task.tool:
                evidence[index] = local_budget
                break
        else:
            evidence.append(local_budget)
    map_snapshot = map_plan(brief, draft, evidence, places, matrix)
    return {
        "brief": asdict(brief),
        "evidence": evidence,
        "budget": budget,
        "draft": draft,
        "map_plan": map_snapshot,
        "draft_error": draft_error,
        "generation_seconds": round(time.monotonic() - started, 2),
        "partial": any(
            item["status"] != "success" and not item.get("optional") for item in evidence
        ),
    }


class MapPoint(BaseModel):
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False)
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False)


class MapRouteRequest(BaseModel):
    mode: Literal["driving", "walking", "transit"]
    points: list[MapPoint] = Field(min_length=2, max_length=5)
    departure_date: date
    departure_time: str = Field(default="09:00", pattern=r"^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")
    timezone: str = Field(default="", max_length=100)


@app.get("/api/map/config")
async def map_config():
    return {
        "modes": route_modes(),
        "tile_url": os.getenv("MAP_TILE_URL", "").strip()
        or "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
        "tile_attribution": os.getenv("MAP_TILE_ATTRIBUTION", "").strip()[:180],
    }


@app.post("/api/map/route")
async def map_route(payload: MapRouteRequest):
    if not route_modes()[payload.mode]:
        raise HTTPException(503, "This travel mode is not available yet.")
    if payload.mode == "transit" and payload.departure_date < date.today():
        raise HTTPException(422, "Choose a current or future day for public transport.")
    arguments = payload.model_dump(mode="json")
    async with provider_slots:
        evidence = await fetch_evidence([Task("Map route", "get_itinerary_route", arguments)])
    item = evidence[0] if evidence else {}
    if item.get("status") != "success":
        raise HTTPException(
            503, "No verified route returned. Try another mode or check again later."
        )
    result = item.get("result") or {}
    if result.get("mode") != payload.mode or not result.get("geometry"):
        raise HTTPException(503, "No complete route returned.")
    return result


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
        arguments = {"city": destination}
        if (
            p.departure
            and p.return_date
            and p.return_date >= date.today()
            and p.departure <= p.return_date
        ):
            arguments.update(
                start_date=str(max(p.departure, date.today())), end_date=str(p.return_date)
            )
        return [Task("Weather", "get_weather_forecast", arguments)]
    if kind == "routes":
        return [Task("Route", "get_driving_route", {"origin": origin, "destination": destination})]
    raise HTTPException(404, "Unknown search type.")


@app.post("/api/search/{kind}")
async def search(kind: str, payload: SearchRequest):
    tasks = search_tasks(kind, payload)
    async with provider_slots:
        if kind == "flights":
            live_timeout = Settings.from_env().plan_live_timeout_seconds
            return {
                "evidence": await fetch_evidence(
                    tasks, session_timeout=live_timeout, task_timeout=live_timeout - 8
                )
            }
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


@app.get("/service-worker.js", include_in_schema=False)
async def service_worker():
    source = (WEB / "service-worker.js").read_text(encoding="utf-8")
    return Response(
        source.replace("__ASSET_VERSION__", ASSET_VERSION),
        media_type="application/javascript",
        headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"},
    )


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
