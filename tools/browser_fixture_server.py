"""Local-only fixture provider server for repeatable browser smoke checks."""

import os
import tempfile

import uvicorn

import web_app


async def fake_fetch(tasks):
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
        elif t.tool == "get_weather_forecast":
            result = {
                "source": "Smoke fixture",
                "current": {"temperature_2m": 24, "weather_code": 0, "time": "2027-01-01T12:00"},
                "location": {"name": "Jaipur", "country": "India"},
                "forecast": [],
                "forecast_scope": "current_only",
            }
        out.append(
            {
                "agent": t.agent,
                "tool": t.tool,
                "arguments": t.arguments,
                "status": "success",
                "result": result,
                "elapsed_seconds": 0.1,
            }
        )
    return out


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as db_dir:
        os.environ["VOYAGEGRAPH_DB_PATH"] = os.path.join(db_dir, "smoke.sqlite3")
        web_app.fetch_evidence = fake_fetch
        uvicorn.run(web_app.app, host="127.0.0.1", port=8765)
