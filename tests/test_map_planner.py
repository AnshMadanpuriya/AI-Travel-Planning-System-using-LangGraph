from datetime import date, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient

import web_app
from travel_planner.itinerary import available_places, build_itinerary_cards
from travel_planner.map_planner import coordinates, map_plan, optimize_assignments, weekly_hours
from travel_planner.map_routes import decode_polyline, itinerary_route_data
from travel_planner.workspace import TripBrief


def p(lat, lon):
    return {"latitude": lat, "longitude": lon}


def place(name, lat, lon, hours=None):
    return {"id": name, "name": name, "coordinates": p(lat, lon), "weekly_hours": hours or {}}


def test_explicit_hours_and_coordinate_validation():
    assert weekly_hours(
        {
            "Monday": "9:00 AM–5:00 PM",
            "Tuesday": "Closed",
            "Wednesday": "Open 24 hours",
            "Thursday": "9–5 PM",
            "Friday": "9:00 PM–2:00 AM",
        }
    ) == {"monday": [[540, 1020]], "tuesday": [], "wednesday": [[0, 1440]]}
    assert coordinates(p(float("nan"), 1)) is None
    assert coordinates(p(91, 1)) is None
    assert coordinates(p(0, 0)) == p(0, 0)


def test_geographic_grouping_closed_days_and_order():
    # Interleaved attractions from two distant neighborhoods.
    stops = [
        place("A", 51.5, -0.10),
        place("B", 51.7, -0.30),
        place("C", 51.5005, -0.10),
        place("D", 51.701, -0.30),
    ]
    groups, remaining = optimize_assignments(
        stops, [date(2027, 1, 4), date(2027, 1, 5)], p(51.5, -0.10)
    )
    assert [{s["id"] for s in group} for group in groups] == [{"A", "C"}, {"B", "D"}]
    assert groups[0][0]["id"] == "A"
    assert not remaining
    closed = place("Closed Monday", 51.5, -0.1, {"monday": [], "tuesday": [[840, 1020]]})
    groups, _ = optimize_assignments([closed], [date(2027, 1, 4), date(2027, 1, 5)])
    assert groups[0] == [None, None]
    assert groups[1][0] is None and groups[1][1] == closed


def test_map_and_itinerary_share_same_stops():
    brief = TripBrief("Indore", "London", date(2027, 1, 3), date(2027, 1, 6))
    evidence = [
        {
            "tool": "search_local_places",
            "status": "success",
            "result": {"places": [place("A", 51.5, -0.1), place("B", 51.51, -0.1)]},
        },
        {
            "tool": "search_hotels",
            "status": "success",
            "result": {"hotels": [{"name": "Hotel", "coordinates": p(51.49, -0.1)}]},
        },
        {
            "tool": "get_weather_forecast",
            "status": "success",
            "result": {"location": {**p(51.5, -0.1), "timezone": "Europe/London"}},
        },
    ]
    draft = build_itinerary_cards(brief, evidence)
    result = map_plan(brief, draft, evidence, available_places(evidence))
    assert result["default_base_id"] == "stays-0"
    assert result["timezone"] == "Europe/London"
    assert result["days"][0]["stops"] == result["days"][-1]["stops"] == []
    assert [s["name"] for s in result["days"][1]["stops"]] == [
        a["title"] for a in draft["days"][1]["activities"][:2]
    ]
    assert len({s["id"] for d in result["days"] for s in d["stops"]}) == 2


def test_osrm_route_and_no_fake_duration(monkeypatch):
    monkeypatch.setenv("OSRM_BASE_URL", "https://router.example")
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "code": "Ok",
                "routes": [
                    {
                        "distance": 1000,
                        "duration": 180,
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[-0.1, 51.5], [-0.2, 51.5]],
                        },
                        "legs": [{"distance": 1000, "duration": 180}],
                    }
                ],
            },
        )

    monkeypatch.setattr("travel_planner.map_routes.requests.get", get)
    result = itinerary_route_data("driving", [p(51.5, -0.1), p(51.5, -0.2)], "2027-01-04")
    assert result["distance_m"] == 1000 and result["duration_s"] == 180
    assert result["geometry"][0][0] == [-0.1, 51.5]
    assert "/route/v1/driving/" in calls[0][0]
    monkeypatch.delenv("OSRM_WALK_BASE_URL", raising=False)
    assert "error" in itinerary_route_data("walking", [p(51.5, -0.1), p(51.5, -0.2)], "2027-01-04")
    monkeypatch.setenv("OSRM_WALK_BASE_URL", "https://foot.example")
    assert (
        itinerary_route_data("walking", [p(51.5, -0.1), p(51.5, -0.2)], "2027-01-04")["mode"]
        == "walking"
    )
    assert "/route/v1/foot/" in calls[-1][0]


def test_transit_graphql_and_route_geometry(monkeypatch):
    encoded = "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    assert decode_polyline(encoded)[0] == [-120.2, 38.5]
    monkeypatch.setenv("OTP_GRAPHQL_URL", "https://otp.example/otp/gtfs/v1")
    monkeypatch.setenv("OTP_BEARER_TOKEN", "secret")

    def post(url, **kwargs):
        assert kwargs["headers"]["Authorization"] == "Bearer secret"
        assert "planConnection" in kwargs["json"]["query"]
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {
                "data": {
                    "planConnection": {
                        "edges": [
                            {
                                "node": {
                                    "start": "2027-01-04T09:05:00+00:00",
                                    "end": "2027-01-04T09:30:00+00:00",
                                    "duration": 1500,
                                    "legs": [
                                        {
                                            "mode": "BUS",
                                            "distance": 1000,
                                            "legGeometry": {"points": encoded},
                                        }
                                    ],
                                }
                            }
                        ]
                    }
                }
            },
        )

    monkeypatch.setattr("travel_planner.map_routes.requests.post", post)
    result = itinerary_route_data(
        "transit", [p(38.5, -120.2), p(43.252, -126.453)], "2027-01-04", timezone="Europe/London"
    )
    assert result["duration_s"] == 1800 and result["legs"][0]["modes"] == ["BUS"]


def test_route_api_protects_provider_keys_and_validates(monkeypatch):
    client = TestClient(web_app.app)
    monkeypatch.setenv("OSRM_BASE_URL", "https://secret.example")
    monkeypatch.setenv("OTP_BEARER_TOKEN", "secret")
    assert "secret" not in client.get("/api/map/config").text
    assert client.get("/api/map/config").json()["modes"]["driving"]
    request = {
        "mode": "driving",
        "points": [p(51.5, -0.1), p(51.5, -0.2)],
        "departure_date": str(date.today() + timedelta(days=1)),
    }

    async def fetch(tasks):
        assert tasks[0].tool == "get_itinerary_route"
        assert tasks[0].arguments["points"] == request["points"]
        return [
            {
                "status": "success",
                "result": {"mode": "driving", "geometry": [[[-0.1, 51.5], [-0.2, 51.5]]]},
            }
        ]

    monkeypatch.setattr(web_app, "fetch_evidence", fetch)
    assert client.post("/api/map/route", json=request).status_code == 200
    assert (
        client.post("/api/map/route", json={**request, "points": [p(100, 0), p(0, 0)]}).status_code
        == 422
    )
    monkeypatch.delenv("OSRM_BASE_URL", raising=False)
    assert client.post("/api/map/route", json=request).status_code == 503


def test_duration_matrix_changes_order(monkeypatch):
    from travel_planner.map_routes import route_matrix_data

    monkeypatch.setenv("OSRM_BASE_URL", "https://router.example")
    points = [p(51.5, -0.1), p(51.51, -0.1), p(51.52, -0.1)]
    table = [[0, 600, 60], [600, 0, 300], [60, 300, 0]]

    def get(url, **kwargs):
        assert "/table/v1/driving/" in url
        return SimpleNamespace(
            raise_for_status=lambda: None, json=lambda: {"code": "Ok", "durations": table}
        )

    monkeypatch.setattr("travel_planner.map_routes.requests.get", get)
    result = route_matrix_data("driving", points)
    assert result["durations"] == table
    stops = [place("A", 51.51, -0.1), place("B", 51.52, -0.1)]

    def cost(a, b):
        return table[points.index(a)][points.index(b)]

    groups, _ = optimize_assignments(stops, [date(2027, 1, 4)], points[0], cost)
    assert [s["id"] for s in groups[0]] == ["B", "A"]
