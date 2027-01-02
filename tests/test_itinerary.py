import asyncio
from datetime import date, timedelta
from types import SimpleNamespace

from travel_planner.itinerary import (
    available_places,
    build_itinerary_cards,
    merge_batch,
    synthesize_itinerary,
)
from travel_planner.workspace import Task, TripBrief, fetch_evidence


def trip():
    start = date.today() + timedelta(days=7)
    return TripBrief("Indore", "London", start, start + timedelta(days=7))


def evidence():
    return [
        {
            "status": "success",
            "tool": "search_local_places",
            "result": {
                "source": "Google Maps via SerpApi",
                "places": [
                    {
                        "name": "Museum",
                        "address": "London",
                        "coordinates": {"latitude": 51.5, "longitude": -0.1},
                    }
                ],
            },
        }
    ]


def day(n, place_id="p1"):
    return {
        "day": n,
        "title": "Culture and local food",
        "activities": [
            {
                "slot": slot,
                "title": "Explore",
                "detail": "Allow time to explore the area.",
                "place_id": place_id if slot == "Morning" else "",
            }
            for slot in ("Morning", "Afternoon", "Evening")
        ],
    }


def test_complete_dates_and_evidence():
    brief = trip()
    plan = build_itinerary_cards(brief, evidence())
    assert len(plan["days"]) == 8
    assert plan["days"][0]["date"] == str(brief.departure)
    assert plan["days"][-1]["date"] == str(brief.return_date)
    assert plan["days"][1]["activities"][0]["place"]["name"] == "Museum"
    assert plan["days"][0]["title"] == "Travel & settle in"
    assert len({d["title"] for d in plan["days"]}) == 8


def test_batch_rejects_invalid_and_unrequested():
    plan = build_itinerary_cards(trip(), evidence())
    bad = day(3, "invented")
    price = day(4)
    price["activities"][0]["detail"] = "Entry is £20"
    count = merge_batch(
        plan, {"days": [day(1), day(2), bad, price]}, [2, 3, 4], available_places(evidence())
    )
    assert count == 1
    assert plan["days"][1]["personalized"]
    assert not plan["days"][2]["personalized"]
    assert not plan["days"][3]["personalized"]


def test_truncated_response_retains_full_schedule(monkeypatch):
    import json

    import langchain_groq

    monkeypatch.setenv("GROQ_API_KEY", "test")

    class MockModel:
        def __init__(self, **kwargs):
            self.calls = 0

        async def ainvoke(self, *args, **kwargs):
            self.calls += 1
            return SimpleNamespace(
                response_metadata={"finish_reason": "stop" if self.calls == 1 else "length"},
                content=json.dumps({"days": [day(2), day(3), day(4)]})
                if self.calls == 1
                else '{"days":[',
            )

    monkeypatch.setattr(langchain_groq, "ChatGroq", MockModel)
    plan = asyncio.run(synthesize_itinerary(trip(), evidence()))
    assert plan["ai_days"] == 3
    assert plan["fallback_days"] == 3
    assert len(plan["days"]) == 8


def test_missing_optional_route_skipped_without_mcp(monkeypatch):
    monkeypatch.delenv("OSRM_BASE_URL", raising=False)
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    result = asyncio.run(fetch_evidence([Task("Route", "get_driving_route", {})]))
    assert result[0]["status"] == "skipped"
    assert result[0]["optional"]
    assert "OSRM_BASE_URL" in result[0]["result"]["error"]
