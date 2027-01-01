"""Road search fallback and configuration regression coverage."""

import pytest
import requests

import mcp_server
from travel_planner.map_routes import osrm_request_url, road_search_available, route_modes

POINTS = [{"latitude": 22.7, "longitude": 75.9}, {"latitude": 23.2, "longitude": 77.4}]


@pytest.mark.parametrize(
    "suffix",
    ["", "/", "/route/v1/driving", "/table/v1/driving", "/route/v1/driving/1,2;3,4?overview=false"],
)
def test_osrm_prefix_and_copied_url(monkeypatch, suffix):
    monkeypatch.setenv("OSRM_BASE_URL", "https://router.example/osrm" + suffix)
    assert (
        osrm_request_url("driving", "route", POINTS)
        == "https://router.example/osrm/route/v1/driving/75.900000,22.700000;77.400000,23.200000"
    )
    assert "/osrm/table/v1/driving/" in osrm_request_url("driving", "table", POINTS)


@pytest.mark.parametrize(
    "suffix", ["/route/v1/foot", "/route/v1/driving?token=secret", "?overview=false"]
)
def test_invalid_endpoint(monkeypatch, suffix):
    monkeypatch.setenv("OSRM_BASE_URL", "https://router.example/osrm" + suffix)
    with pytest.raises(ValueError):
        osrm_request_url("driving", "route", POINTS)


def configure(monkeypatch):
    monkeypatch.setenv("OSRM_BASE_URL", "https://router.example/osrm/route/v1/driving")
    monkeypatch.setenv("SERPAPI_API_KEY", "test-only-secret")
    monkeypatch.setenv("SERPAPI_ROAD_FALLBACK", "1")
    monkeypatch.setattr(
        mcp_server, "_geocode_city", lambda city: {"name": city, **POINTS[city == "Bhopal"]}
    )


def directions():
    return {
        "directions": [
            {"travel_mode": "Driving", "distance": 190500, "duration": 10800, "via": "NH 52"},
            {"travel_mode": "Transit", "distance": 100, "duration": 1},
            {"travel_mode": "Driving", "distance": -8, "duration": 10},
            {"travel_mode": "Driving", "distance": 201000, "duration": 11400},
        ],
        "places_info": [{"address": "Indore, India"}, {"address": "Bhopal, India"}],
    }


def test_404_then_real_provider_metrics(monkeypatch):
    configure(monkeypatch)
    calls = []

    def fake(url, *, params, timeout=None):
        calls.append((url, params))
        if url.startswith("https://router.example/"):
            response = requests.Response()
            response.status_code = 404
            raise requests.HTTPError("secret URL", response=response)
        return directions()

    monkeypatch.setattr(mcp_server, "_get_json", fake)
    result = mcp_server.driving_route_data("Indore", "Bhopal")
    assert calls[0][0].count("/route/v1/driving") == 1
    assert calls[1][1]["engine"] == "google_maps_directions"
    assert calls[1][1]["travel_mode"] == 0
    assert result["source"] == "Google Maps Directions via SerpApi"
    assert result["distance_km"] == 190.5
    assert result["duration_minutes"] == 180
    assert result["alternatives"] == [{"distance_km": 201.0, "duration_minutes": 190}]
    assert result["provider_attempts"][0]["code"] == "osrm_http_404"
    assert result["checked_at_utc"]
    assert "secret" not in str(result)


def test_serpapi_only_and_optout(monkeypatch):
    configure(monkeypatch)
    monkeypatch.delenv("OSRM_BASE_URL")
    monkeypatch.setattr(mcp_server, "_get_json", lambda *a, **k: directions())
    assert road_search_available()
    assert not route_modes()["driving"]
    assert mcp_server.driving_route_data("Indore", "Bhopal")["distance_km"] == 190.5
    monkeypatch.setenv("SERPAPI_ROAD_FALLBACK", "0")
    assert not road_search_available()
    assert mcp_server.driving_route_data("Indore", "Bhopal")["error_code"] == "not_configured"


def test_both_providers_fail_no_fake_distance(monkeypatch):
    configure(monkeypatch)

    def failure(url, **kwargs):
        if url.startswith("https://router.example/"):
            response = requests.Response()
            response.status_code = 404
            raise requests.HTTPError("hidden credentials", response=response)
        return {"directions": [{"travel_mode": "Driving", "distance": "unknown"}]}

    monkeypatch.setattr(mcp_server, "_get_json", failure)
    result = mcp_server.driving_route_data("Indore", "Bhopal")
    assert "HTTP 404" in result["error"]
    assert len(result["provider_attempts"]) == 2
    assert "distance_km" not in result
    assert "hidden credentials" not in str(result)


def test_qualified_city_geocode(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda *a, **k: {
            "results": [
                {"name": "London", "country": "Canada", **POINTS[0]},
                {"name": "London", "country": "United Kingdom", **POINTS[1]},
            ]
        },
    )
    assert mcp_server._geocode_city("London, United Kingdom")["latitude"] == 23.2


def test_mcp_stdio_road_request_with_local_http_fixture(monkeypatch):
    """Exercise the real MCP subprocess, HTTP request, URL and returned metrics."""
    import json
    import threading
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from urllib.parse import parse_qs, urlsplit

    from travel_planner.workspace import Task, fetch_evidence_sync

    paths = []

    class Router(BaseHTTPRequestHandler):
        def do_GET(self):
            url = urlsplit(self.path)
            paths.append(url.path)
            if url.path == "/geo":
                city = parse_qs(url.query)["name"][0]
                data = {"results": [{"name": city, **POINTS[city == "Bhopal"]}]}
            elif (
                url.path.startswith("/engine/route/v1/driving/")
                and url.path.count("/route/v1/driving") == 1
            ):
                data = {"code": "Ok", "routes": [{"distance": 194200, "duration": 10800}]}
            else:
                self.send_error(404)
                return
            body = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Router) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{server.server_port}"
            monkeypatch.setenv("OSRM_BASE_URL", base + "/engine/route/v1/driving")
            monkeypatch.setenv("OPEN_METEO_GEOCODING_URL", base + "/geo")
            monkeypatch.setenv("SERPAPI_ROAD_FALLBACK", "0")
            monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
            monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
            task = Task("Route", "get_driving_route", {"origin": "Indore", "destination": "Bhopal"})
            result = fetch_evidence_sync([task])[0]
            assert result["status"] == "success", result
            assert result["result"]["distance_km"] == 194.2
            assert paths.count("/geo") == 2
            assert "/engine/route/v1/driving/75.900000,22.700000;77.400000,23.200000" in paths
            monkeypatch.setenv("OSRM_BASE_URL", base + "/wrong/route/v1/driving")
            failed = fetch_evidence_sync([task])[0]
            assert failed["status"] == "error"
            assert failed["result"]["error_code"] == "osrm_http_404"
        finally:
            server.shutdown()
            thread.join()
