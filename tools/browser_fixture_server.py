"""Local-only fixture provider server for repeatable browser smoke checks."""

import asyncio
import os
import tempfile

import uvicorn

import web_app


async def fake_fetch(tasks, **kwargs):
    if any(t.agent == "Outbound" for t in tasks):
        # Let the preview become visible before the fixture trip completes.
        await asyncio.sleep(1.2)
    out = []
    for t in tasks:
        result = {}
        if t.tool == "search_local_places":
            result = {
                "source": "Smoke fixture",
                "places": [
                    {
                        "name": "Museum",
                        "address": "Fixture Museum",
                        "coordinates": {"latitude": 26.91, "longitude": 75.81},
                        "weekly_hours": {},
                    },
                    {
                        "name": "City Park",
                        "coordinates": {"latitude": 26.92, "longitude": 75.82},
                        "weekly_hours": {},
                    },
                ],
            }
        elif t.tool == "search_hotels":
            result = {
                "source": "Smoke fixture",
                "hotels": [
                    {
                        "name": "Fixture Hotel",
                        "coordinates": {"latitude": 26.90, "longitude": 75.80},
                        "nightly_rate_value": 3500,
                        "total_rate_value": 14000,
                        "nightly_rate": "₹3,500",
                        "total_rate": "₹14,000",
                    },
                ],
            }
        elif t.tool == "get_weather_forecast":
            result = {
                "source": "Smoke fixture",
                "current": {"temperature_2m": 24, "weather_code": 0, "time": "2027-01-01T12:00"},
                "location": {"name": "Jaipur", "country": "India"},
                "forecast": [],
                "forecast_scope": "current_only",
            }
        elif t.tool == "get_driving_route":
            if t.arguments.get("destination") == "Unavailable City":
                result = {"error": "The OSRM server could not find its route endpoint (HTTP 404)."}
            else:
                result = {
                    "source": "Smoke fixture",
                    "checked_at_utc": "2027-01-01T12:00:00+00:00",
                    "origin": {"name": t.arguments.get("origin")},
                    "destination": {"name": t.arguments.get("destination")},
                    "distance_km": 123.4,
                    "duration_minutes": 120,
                    "alternatives": [{"distance_km": 130.1, "duration_minutes": 135}],
                    "provider_notice": "Primary routing provider unavailable; alternate verified route shown.",
                }
        out.append(
            {
                "agent": t.agent,
                "tool": t.tool,
                "arguments": t.arguments,
                "status": "error" if "error" in result else "success",
                "result": result,
                "elapsed_seconds": 0.1,
            }
        )
    return out


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as db_dir:
        os.environ["VOYAGEGRAPH_DB_PATH"] = os.path.join(db_dir, "smoke.sqlite3")
        # The Quick plan toggle must remain unchecked even when AI is configured.
        os.environ["GROQ_API_KEY"] = "fixture-key"

        async def unexpected_ai(*args, **kwargs):
            raise AssertionError("The default browser smoke plan should not invoke AI.")

        web_app.synthesize_itinerary = unexpected_ai
        web_app.fetch_evidence = fake_fetch
        uvicorn.run(web_app.app, host="127.0.0.1", port=8765)
