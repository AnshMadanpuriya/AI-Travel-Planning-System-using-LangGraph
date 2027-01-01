"""FastMCP server exposing grounded travel-planning tools."""

from __future__ import annotations

import math
import os
import re
from datetime import UTC, date, datetime
from typing import Any

import requests
from dotenv import load_dotenv
from fastmcp import FastMCP

from travel_planner.budget import build_smart_budget, decimal_number
from travel_planner.map_planner import weekly_hours
from travel_planner.map_routes import itinerary_route_data, route_matrix_data

load_dotenv()

mcp = FastMCP("VoyageGraph Travel Tools")
SERPAPI_URL = "https://serpapi.com/search.json"
OPEN_METEO_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
TAVILY_URL = "https://api.tavily.com/search"
FX_RATE_URL = "https://api.frankfurter.dev/v2/rate"
REQUEST_TIMEOUT = max(int(os.getenv("REQUEST_TIMEOUT_SECONDS", "30")), 5)
_location_cache: dict[str, dict[str, Any]] = {}


def _utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _parse_date(value: str, field_name: str, *, allow_past: bool = False) -> date:
    try:
        parsed = datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError(f"{field_name} must use YYYY-MM-DD format.") from exc
    if not allow_past and parsed < date.today():
        raise ValueError(f"{field_name} cannot be in the past.")
    return parsed


def _safe_error(service: str, error: Exception) -> dict[str, str]:
    if isinstance(error, requests.HTTPError) and error.response is not None:
        return {"error": f"{service} returned HTTP {error.response.status_code}."}
    if isinstance(error, ValueError):
        return {"error": str(error)}
    if isinstance(error, requests.RequestException):
        return {"error": f"{service} could not be reached. Please try again."}
    return {"error": f"{service} failed unexpectedly."}


def _get_json(url: str, *, params: dict[str, Any]) -> dict[str, Any]:
    response = requests.get(url, params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    return response.json()


def _serpapi_request(parameters: dict[str, Any]) -> dict[str, Any]:
    api_key = os.getenv("SERPAPI_API_KEY")
    if not api_key or api_key.startswith("your_"):
        raise ValueError(
            "SERPAPI_API_KEY is not configured, so live flight or hotel data is unavailable."
        )
    data = _get_json(SERPAPI_URL, params={**parameters, "api_key": api_key})
    if data.get("error"):
        raise ValueError("SerpApi reported a search error. Check your provider dashboard.")
    return data


def _resolve_flight_location(place: str) -> dict[str, Any]:
    clean_place = place.strip()
    if not clean_place:
        raise ValueError("Flight location cannot be empty.")

    cache_key = clean_place.casefold()
    if cache_key in _location_cache:
        return _location_cache[cache_key]

    if len(clean_place) == 3 and clean_place.isalpha() and clean_place.isupper():
        resolved = {
            "name": clean_place,
            "search_id": clean_place,
            "airports": [{"code": clean_place, "name": "Provided IATA airport code"}],
        }
        _location_cache[cache_key] = resolved
        return resolved

    data = _serpapi_request(
        {
            "engine": "google_flights_autocomplete",
            "q": clean_place,
            "gl": "in",
            "hl": "en",
            "exclude_regions": "true",
        }
    )
    suggestions = data.get("suggestions", [])
    if not suggestions:
        raise ValueError(f"No airport or city match was found for '{clean_place}'.")

    suggestion = suggestions[0]
    resolved = {
        "name": suggestion.get("name", clean_place),
        "description": suggestion.get("description"),
        "search_id": suggestion.get("id"),
        "airports": [
            {
                "code": airport.get("id"),
                "name": airport.get("name"),
                "city": airport.get("city"),
            }
            for airport in suggestion.get("airports", [])
        ],
    }
    if not resolved["search_id"]:
        raise ValueError(f"No flight search identifier was found for '{clean_place}'.")
    _location_cache[cache_key] = resolved
    return resolved


def build_itinerary(destination: str, days: int, interests: str) -> dict[str, Any]:
    """Pure itinerary skeleton used by the MCP tool and unit tests."""

    if not destination.strip():
        raise ValueError("Destination cannot be empty.")
    if days < 1 or days > 30:
        raise ValueError("Days must be between 1 and 30.")

    plans: list[dict[str, Any]] = []
    for day_number in range(1, days + 1):
        if day_number == 1:
            theme = "Arrival and orientation"
            morning = "Arrive, transfer, and check in"
            afternoon = f"Explore a low-effort neighbourhood in {destination}"
            evening = "Try nearby local food and rest"
        elif day_number == days:
            theme = "Flexible final day and departure"
            morning = "Use buffer time for a nearby attraction or shopping"
            afternoon = "Check out and prepare for the return journey"
            evening = "Departure"
        else:
            theme = f"{interests} discovery"
            morning = f"One major {interests} experience"
            afternoon = "A nearby attraction with realistic travel time"
            evening = "Local culture, food, or a relaxed walk"
        plans.append(
            {
                "day": day_number,
                "theme": theme,
                "morning": morning,
                "afternoon": afternoon,
                "evening": evening,
            }
        )

    return {
        "destination": destination,
        "days": days,
        "interests": interests,
        "itinerary": plans,
        "verification_note": (
            "This is a planning skeleton. Verify attraction hours, tickets, travel time, and closures."
        ),
    }


def build_budget(days: int, travelers: int, daily_budget_per_person_inr: int) -> dict[str, Any]:
    """Pure budget estimate used by the MCP tool and unit tests."""

    if days < 1 or days > 30:
        raise ValueError("Days must be between 1 and 30.")
    if travelers < 1 or travelers > 20:
        raise ValueError("Travelers must be between 1 and 20.")
    if daily_budget_per_person_inr < 1:
        raise ValueError("Daily budget per person must be positive.")

    on_trip_budget = days * travelers * daily_budget_per_person_inr
    return {
        "days": days,
        "travelers": travelers,
        "daily_budget_per_person_inr": daily_budget_per_person_inr,
        "on_trip_budget_inr": on_trip_budget,
        "suggested_split_inr": {
            "stay": round(on_trip_budget * 0.45),
            "food": round(on_trip_budget * 0.25),
            "local_transport": round(on_trip_budget * 0.15),
            "activities_and_buffer": round(on_trip_budget * 0.15),
        },
        "excludes": [
            "intercity flights or trains",
            "visa and insurance",
            "shopping",
        ],
        "note": "This is a planning estimate, not a quoted price.",
    }


def search_flights_data(
    origin: str,
    destination: str,
    departure_date: str,
    adults: int = 1,
    max_price_inr: int = 0,
) -> dict[str, Any]:
    """Fetch a normalized one-way Google Flights snapshot through SerpApi."""

    try:
        if not origin.strip() or not destination.strip():
            raise ValueError("Origin and destination are required.")
        _parse_date(departure_date, "departure_date")
        if adults < 1 or adults > 9:
            raise ValueError("Adults must be between 1 and 9.")
        if max_price_inr < 0:
            raise ValueError("Maximum flight price cannot be negative.")

        origin_location = _resolve_flight_location(origin)
        destination_location = _resolve_flight_location(destination)
        if origin_location["search_id"] == destination_location["search_id"]:
            raise ValueError("Origin and destination must be different.")

        parameters: dict[str, Any] = {
            "engine": "google_flights",
            "departure_id": origin_location["search_id"],
            "arrival_id": destination_location["search_id"],
            "outbound_date": departure_date,
            "type": "2",
            "travel_class": "1",
            "adults": adults,
            "currency": "INR",
            "gl": "in",
            "hl": "en",
            "sort_by": "2",
            "deep_search": "false",
        }
        if max_price_inr:
            parameters["max_price"] = max_price_inr

        data = _serpapi_request(parameters)
        raw_offers = data.get("best_flights", []) + data.get("other_flights", [])
        offers: list[dict[str, Any]] = []
        for raw_offer in raw_offers[:5]:
            segments = raw_offer.get("flights", [])
            if not segments:
                continue
            first, last = segments[0], segments[-1]
            offers.append(
                {
                    "airlines": list(
                        dict.fromkeys(
                            segment.get("airline") for segment in segments if segment.get("airline")
                        )
                    ),
                    "flight_numbers": [
                        segment.get("flight_number")
                        for segment in segments
                        if segment.get("flight_number")
                    ],
                    "departure": first.get("departure_airport"),
                    "arrival": last.get("arrival_airport"),
                    "stops": max(len(segments) - 1, 0),
                    "layovers": raw_offer.get("layovers", []),
                    "duration_minutes": raw_offer.get("total_duration"),
                    "price_inr": raw_offer.get("price"),
                    "price_scope": "single_traveler" if adults == 1 else "unconfirmed",
                    "emissions_grams": (raw_offer.get("carbon_emissions") or {}).get("this_flight"),
                }
            )

        return {
            "source": "Google Flights via SerpApi",
            "data_type": "live_search_snapshot",
            "checked_at_utc": data.get("search_metadata", {}).get("processed_at", _utc_now()),
            "origin": origin_location,
            "destination": destination_location,
            "departure_date": departure_date,
            "adults": adults,
            "currency": "INR",
            "offers": offers,
            "message": None if offers else "No flight options were returned for this search.",
            "verification_note": (
                "Verify final fare, taxes, baggage, passenger price scope, and seat availability "
                "on the airline or booking page."
            ),
        }
    except Exception as error:
        return _safe_error("Flight search", error)


def search_hotels_data(
    destination: str,
    check_in_date: str,
    check_out_date: str,
    adults: int = 2,
    max_price_per_night_inr: int = 0,
) -> dict[str, Any]:
    """Fetch a normalized Google Hotels snapshot through SerpApi."""

    try:
        if not destination.strip():
            raise ValueError("Destination is required.")
        check_in = _parse_date(check_in_date, "check_in_date")
        check_out = _parse_date(check_out_date, "check_out_date")
        if check_out <= check_in:
            raise ValueError("check_out_date must be after check_in_date.")
        if adults < 1 or adults > 9:
            raise ValueError("Adults must be between 1 and 9.")
        if max_price_per_night_inr < 0:
            raise ValueError("Maximum nightly price cannot be negative.")

        parameters: dict[str, Any] = {
            "engine": "google_hotels",
            "q": f"Hotels in {destination}",
            "check_in_date": check_in_date,
            "check_out_date": check_out_date,
            "adults": adults,
            "currency": "INR",
            "gl": "in",
            "hl": "en",
            "sort_by": "8",
        }
        if max_price_per_night_inr:
            parameters["max_price"] = max_price_per_night_inr

        data = _serpapi_request(parameters)
        hotels: list[dict[str, Any]] = []
        for property_data in data.get("properties", [])[:5]:
            nightly_rate = property_data.get("rate_per_night") or {}
            total_rate = property_data.get("total_rate") or {}
            hotels.append(
                {
                    "name": property_data.get("name"),
                    "type": property_data.get("type"),
                    "hotel_class": property_data.get("hotel_class"),
                    "coordinates": property_data.get("gps_coordinates"),
                    "rating": property_data.get("overall_rating"),
                    "reviews": property_data.get("reviews"),
                    "nightly_rate": nightly_rate.get("after_taxes_fees")
                    or nightly_rate.get("display_price")
                    or nightly_rate.get("lowest"),
                    "nightly_rate_value": nightly_rate.get("extracted_after_taxes_fees")
                    or nightly_rate.get("extracted_display_price")
                    or nightly_rate.get("extracted_lowest"),
                    "total_rate": total_rate.get("after_taxes_fees")
                    or total_rate.get("display_price")
                    or total_rate.get("lowest"),
                    "total_rate_value": total_rate.get("extracted_after_taxes_fees")
                    or total_rate.get("extracted_display_price")
                    or total_rate.get("extracted_lowest"),
                    "free_cancellation": property_data.get("free_cancellation"),
                    "amenities": (property_data.get("amenities") or [])[:8],
                }
            )

        return {
            "source": "Google Hotels via SerpApi",
            "data_type": "live_search_snapshot",
            "checked_at_utc": data.get("search_metadata", {}).get("processed_at", _utc_now()),
            "destination": destination,
            "check_in_date": check_in_date,
            "check_out_date": check_out_date,
            "adults": adults,
            "currency": "INR",
            "hotels": hotels,
            "message": None if hotels else "No hotels were returned for this search.",
            "verification_note": (
                "Verify room type, taxes, cancellation rules, and final availability before booking."
            ),
        }
    except Exception as error:
        return _safe_error("Hotel search", error)


def search_guides_data(query: str, max_results: int = 5) -> dict[str, Any]:
    """Search current travel guidance using Tavily when configured."""

    try:
        api_key = os.getenv("TAVILY_API_KEY")
        if not api_key or api_key.startswith("your_"):
            raise ValueError(
                "TAVILY_API_KEY is not configured, so live destination research is unavailable."
            )
        if not query.strip():
            raise ValueError("Search query cannot be empty.")
        response = requests.post(
            TAVILY_URL,
            json={
                "api_key": api_key,
                "query": query,
                "search_depth": "advanced",
                "max_results": min(max(max_results, 1), 8),
                "include_answer": False,
            },
            timeout=REQUEST_TIMEOUT,
        )
        response.raise_for_status()
        data = response.json()
        return {
            "source": "Tavily web search",
            "checked_at_utc": _utc_now(),
            "query": query,
            "results": [
                {
                    "title": result.get("title"),
                    "url": result.get("url"),
                    "snippet": (result.get("content") or "")[:500],
                }
                for result in data.get("results", [])
            ],
            "verification_note": "Open the cited source before relying on time-sensitive guidance.",
        }
    except Exception as error:
        return _safe_error("Destination research", error)


@mcp.tool()
def search_flights(
    origin: str,
    destination: str,
    departure_date: str,
    adults: int = 1,
    max_price_inr: int = 0,
) -> dict[str, Any]:
    """Search live one-way flight options for exact cities and a YYYY-MM-DD departure date."""

    return search_flights_data(origin, destination, departure_date, adults, max_price_inr)


@mcp.tool()
def search_hotels(
    destination: str,
    check_in_date: str,
    check_out_date: str,
    adults: int = 2,
    max_price_per_night_inr: int = 0,
) -> dict[str, Any]:
    """Search live hotels for exact YYYY-MM-DD check-in and check-out dates."""

    return search_hotels_data(
        destination, check_in_date, check_out_date, adults, max_price_per_night_inr
    )


def _weather_json(url: str, params: dict[str, Any]) -> dict[str, Any]:
    # Keep the two network calls within the MCP task timeout. An invalid
    # forecast query should never consume the entire trip-planning deadline.
    response = requests.get(url, params=params, timeout=min(REQUEST_TIMEOUT, 7))
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict) or data.get("error"):
        raise ValueError("Weather provider did not return usable data.")
    return data


def _weather_fallback(city: str, requested_range, previous_error: dict) -> dict:
    """Use the already-configured SerpApi current-weather answer box, if returned."""
    key = os.getenv("SERPAPI_API_KEY", "").strip()
    if not key or key.startswith("your_"):
        return {
            **previous_error,
            "resolution": "Check the server connection, or retry from the Weather page. No forecast is invented.",
        }
    try:
        data = _weather_json(
            SERPAPI_URL,
            {
                "engine": "google_light",
                "q": f"weather in {city}",
                "hl": "en",
                "gl": "in",
                "api_key": key,
            },
        )
        weather = data.get("answer_box") or {}
        if weather.get("type") != "weather_result" or not weather.get("location"):
            return previous_error
        temp = float(weather["temperature"])
        unit = weather.get("unit")
        if unit == "F":
            temp = (temp - 32) * 5 / 9
        elif unit != "C":
            return previous_error
        if not math.isfinite(temp) or not -100 <= temp <= 100:
            return previous_error
        return {
            "source": "Google weather via SerpApi",
            "checked_at_utc": _utc_now(),
            "location": {"name": str(weather["location"])[:150], "country": ""},
            "current": {
                "temperature_2m": round(temp, 1),
                "description": str(weather.get("weather") or "")[:120],
            },
            "forecast": [],
            "forecast_scope": "current_only",
            "requested_range": requested_range,
            "note": "Current search weather only; no dated forecast was returned. Check the returned location.",
            "provider_notice": "Primary forecast provider unavailable; alternate current weather is shown.",
        }
    except Exception:
        return previous_error


def weather_data(city: str, start_date: str = "", end_date: str = "") -> dict[str, Any]:
    """Current weather plus the verified next-16-day outlook. Date filtering is local."""
    city = city.strip()
    if not city or len(city) > 120:
        return {"error": "Enter a city name."}
    requested_range = None
    try:
        if start_date or end_date:
            if not (start_date and end_date):
                raise ValueError("Provide both start_date and end_date, or leave both empty.")
            start = _parse_date(start_date, "start_date")
            end = _parse_date(end_date, "end_date")
            if end < start:
                raise ValueError("end_date must be on or after start_date.")
            requested_range = [start.isoformat(), end.isoformat()]
    except ValueError as error:
        return _safe_error("Weather dates", error)
    try:
        geocoding = _weather_json(
            os.getenv("OPEN_METEO_GEOCODING_URL") or OPEN_METEO_GEOCODING_URL,
            {"name": city, "count": 5, "language": "en", "format": "json"},
        )
        locations = geocoding.get("results") or []
        if not locations:
            raise ValueError(f"No weather location was found for '{city}'. Try city, country.")
        location = locations[0]
        params = {
            "latitude": location["latitude"],
            "longitude": location["longitude"],
            "current": "temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
            "timezone": "auto",
            "forecast_days": 16,
            "temperature_unit": "celsius",
        }
        api_key = os.getenv("OPEN_METEO_API_KEY", "").strip()
        if api_key:
            params["apikey"] = api_key
        # Open-Meteo forbids mixing forecast_days with start/end date parameters.
        data = _weather_json(
            os.getenv("OPEN_METEO_FORECAST_URL") or OPEN_METEO_FORECAST_URL, params
        )
        daily = data.get("daily") or {}

        def value(key, i):
            values = daily.get(key)
            return values[i] if isinstance(values, list) and i < len(values) else None

        outlook = [
            {
                "date": day,
                "weather_code": value("weather_code", i),
                "min_c": value("temperature_2m_min", i),
                "max_c": value("temperature_2m_max", i),
                "precipitation_probability_percent": value("precipitation_probability_max", i),
            }
            for i, day in enumerate(daily.get("time") or [])
            if isinstance(day, str)
        ]
        current = data.get("current") or {}
        if not isinstance(current, dict):
            current = {}
        if current.get("temperature_2m") is None and not outlook:
            raise ValueError("Weather provider returned no current weather or daily outlook.")
        forecast, scope = outlook, "near_term"
        if requested_range:
            matched = [
                item for item in outlook if requested_range[0] <= item["date"] <= requested_range[1]
            ]
            if matched:
                forecast = matched
                scope = (
                    "trip_dates" if len(matched) == (end - start).days + 1 else "partial_trip_dates"
                )
            else:
                scope = "outside_horizon"
        notes = {
            "near_term": "Next available daily forecast. Conditions may change.",
            "trip_dates": "Forecast for your travel dates. Conditions may change.",
            "partial_trip_dates": "Only part of the trip is within the forecast horizon; remaining days are not predicted.",
            "outside_horizon": "Your travel dates are outside the forecast horizon. Current weather and the near-term outlook are shown instead.",
        }
        return {
            "source": "Open-Meteo",
            "checked_at_utc": _utc_now(),
            "location": {
                "name": location.get("name"),
                "country": location.get("country"),
                "timezone": data.get("timezone") or location.get("timezone"),
                "latitude": location.get("latitude"),
                "longitude": location.get("longitude"),
            },
            "current": current,
            "forecast": forecast,
            "forecast_scope": scope,
            "requested_range": requested_range,
            "note": notes[scope],
        }
    except Exception as error:
        # Never leak URL or key details, and never substitute made-up data.
        if isinstance(error, requests.HTTPError) and error.response is not None:
            failure = {"error": f"Weather provider returned HTTP {error.response.status_code}."}
        elif isinstance(error, requests.RequestException):
            failure = {"error": "Weather provider could not be reached."}
        elif isinstance(error, ValueError) and str(error).startswith("No weather location"):
            failure = {"error": str(error)}
        else:
            failure = {"error": "Weather provider returned incomplete data."}
        return _weather_fallback(city, requested_range, failure)


@mcp.tool()
def get_weather_forecast(city: str, start_date: str = "", end_date: str = "") -> dict[str, Any]:
    """Get current weather and verified forecasts; future dates outside the horizon show a near-term outlook."""
    return weather_data(city, start_date, end_date)


@mcp.tool()
def search_destination_guides(query: str, max_results: int = 5) -> dict[str, Any]:
    """Search current attractions, travel advice, entry rules, or local guidance with citations."""

    return search_guides_data(query, max_results)


@mcp.tool()
def create_itinerary(
    destination: str,
    days: int,
    interests: str = "sightseeing and local food",
) -> dict[str, Any]:
    """Create a realistic day-by-day planning skeleton for a destination."""

    try:
        return build_itinerary(destination, days, interests)
    except Exception as error:
        return _safe_error("Itinerary builder", error)


@mcp.tool()
def calculate_trip_budget(
    days: int,
    travelers: int,
    daily_budget_per_person_inr: int,
) -> dict[str, Any]:
    """Calculate a transparent on-trip INR budget estimate excluding intercity transport."""

    try:
        return build_budget(days, travelers, daily_budget_per_person_inr)
    except Exception as error:
        return _safe_error("Budget calculator", error)


@mcp.tool()
def build_smart_trip_budget(
    budget_inr: int, reserve_percent: int, days: int, travelers: int, evidence: list[dict[str, Any]]
) -> dict[str, Any]:
    """Reconcile normalized flight and stay evidence with the trip budget and reserve."""
    try:
        return build_smart_budget(budget_inr, reserve_percent, days, travelers, evidence[:12])
    except Exception as error:
        return _safe_error("Smart budget", error)


def exchange_rate_data(base: str, quote: str, rate_date: str = "") -> dict[str, Any]:
    """Lookup a dated reference rate; never substitute a guessed rate."""
    try:
        base, quote = base.upper(), quote.upper()
        if not re.fullmatch(r"[A-Z]{3}", base) or not re.fullmatch(r"[A-Z]{3}", quote):
            raise ValueError("Use valid three-letter currency codes.")
        requested = _parse_date(rate_date, "rate_date", allow_past=True) if rate_date else None
        if requested and requested > date.today():
            raise ValueError("Reference rates cannot be requested for future dates.")
        if base == quote:
            return {
                "base": base,
                "quote": quote,
                "rate": "1",
                "rate_date": str(requested or date.today()),
                "checked_at_utc": _utc_now(),
                "source": "Same-currency conversion",
            }
        # Bound latest reference rates to the server's calendar date, rather
        # than accepting a future-dated provider snapshot near a date boundary.
        as_of = requested or date.today()
        data = _get_json(f"{FX_RATE_URL}/{base}/{quote}", params={"date": as_of.isoformat()})
        rate = decimal_number(data.get("rate"))
        published = _parse_date(str(data.get("date", "")), "published date", allow_past=True)
        if (
            data.get("base") != base
            or data.get("quote") != quote
            or rate is None
            or not 0 < rate <= 1_000_000_000
            or published > (requested or date.today())
        ):
            raise ValueError("The exchange-rate provider returned an invalid reference rate.")
        return {
            "base": base,
            "quote": quote,
            "rate": str(rate),
            "rate_date": str(published),
            "checked_at_utc": _utc_now(),
            "source": "Frankfurter reference rates",
        }
    except Exception as error:
        return _safe_error("Exchange rate", error)


@mcp.tool()
def get_exchange_rate(base: str, quote: str, rate_date: str = "") -> dict[str, Any]:
    """Fetch a published reference rate with its effective date and lookup timestamp."""
    return exchange_rate_data(base, quote, rate_date)


def _geocode_city(city: str) -> dict[str, Any]:
    if not city.strip() or len(city) > 120:
        raise ValueError("Enter a valid city name.")
    data = _get_json(
        OPEN_METEO_GEOCODING_URL,
        params={"name": city, "count": 1, "language": "en", "format": "json"},
    )
    results = data.get("results", [])
    if not results:
        raise ValueError("City could not be located.")
    location = results[0]
    return {
        "name": location.get("name"),
        "country": location.get("country"),
        "latitude": location["latitude"],
        "longitude": location["longitude"],
    }


def driving_route_data(origin: str, destination: str) -> dict[str, Any]:
    """Use explicitly configured OSRM infrastructure, never an implicit demo service."""
    try:
        base = os.getenv("OSRM_BASE_URL", "").strip().rstrip("/")
        if not base:
            raise ValueError("OSRM_BASE_URL is not configured; road routing is unavailable.")
        if origin.strip().casefold() == destination.strip().casefold():
            raise ValueError("Choose two different cities.")
        start, end = _geocode_city(origin), _geocode_city(destination)
        coordinates = ";".join(
            f"{point['longitude']},{point['latitude']}" for point in (start, end)
        )
        data = _get_json(
            f"{base}/route/v1/driving/{coordinates}",
            params={"overview": "false", "steps": "false"},
        )
        if data.get("code") != "Ok" or not data.get("routes"):
            raise ValueError("No road route was returned between these cities.")
        route = data["routes"][0]
        return {
            "source": "OSRM / OpenStreetMap contributors",
            "checked_at_utc": _utc_now(),
            "origin": start,
            "destination": end,
            "distance_km": round(route["distance"] / 1000, 1),
            "duration_minutes": round(route["duration"] / 60),
            "verification_note": "Modelled road route, not live traffic or a guaranteed travel time.",
        }
    except Exception as error:
        return _safe_error("Road routing", error)


def local_places_data(destination: str, category: str) -> dict[str, Any]:
    try:
        if not destination.strip() or len(destination) > 120:
            raise ValueError("Enter a valid destination.")
        if category not in {"attractions", "restaurants", "parks", "museums"}:
            raise ValueError("Choose attractions, restaurants, parks, or museums.")
        data = _serpapi_request(
            {
                "engine": "google_maps",
                "type": "search",
                "q": f"{category} in {destination}",
                "hl": "en",
            }
        )
        return {
            "source": "Google Maps via SerpApi",
            "checked_at_utc": _utc_now(),
            "destination": destination,
            "category": category,
            "places": [
                {
                    "name": place.get("title"),
                    "address": place.get("address"),
                    "rating": place.get("rating"),
                    "reviews": place.get("reviews"),
                    "coordinates": place.get("gps_coordinates"),
                    "weekly_hours": weekly_hours(place.get("operating_hours")),
                }
                for place in data.get("local_results", [])[:8]
            ],
            "verification_note": "Search snapshot; confirm location, opening hours and admission directly.",
        }
    except Exception as error:
        return _safe_error("Local places", error)


@mcp.tool()
def get_driving_route(origin: str, destination: str) -> dict[str, Any]:
    """Get estimated road distance and driving duration between geocoded cities."""
    return driving_route_data(origin, destination)


@mcp.tool()
def search_local_places(destination: str, category: str = "attractions") -> dict[str, Any]:
    """Find current attractions, restaurants, parks or museums with map coordinates."""
    return local_places_data(destination, category)


@mcp.tool()
def get_itinerary_route(
    mode: str,
    points: list[dict[str, float]],
    departure_date: str,
    departure_time: str = "09:00",
    timezone: str = "",
) -> dict[str, Any]:
    """Get route geometry and travel estimates for ordered attraction and hotel coordinates."""
    return itinerary_route_data(
        mode, points, departure_date, departure_time, timezone, min(REQUEST_TIMEOUT, 8)
    )


@mcp.tool()
def get_day_route_matrix(mode: str, points: list[dict[str, float]]) -> dict[str, Any]:
    """Return a bounded driving/walking duration matrix from authorized OSRM infrastructure."""
    return route_matrix_data(mode, points, min(REQUEST_TIMEOUT, 8))


if __name__ == "__main__":
    mcp.run()
