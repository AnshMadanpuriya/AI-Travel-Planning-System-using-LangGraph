"""Authorized OSRM and OpenTripPlanner routing adapters (no implicit demo endpoints)."""

from __future__ import annotations

import math
import os
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

import requests

from .map_planner import coordinates

MODE_ENV = {
    "driving": "OSRM_BASE_URL",
    "walking": "OSRM_WALK_BASE_URL",
    "transit": "OTP_GRAPHQL_URL",
}


def route_modes():
    return {mode: bool(os.getenv(key, "").strip()) for mode, key in MODE_ENV.items()}


def _number(value):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value < 0
    ):
        raise ValueError("Invalid route metric.")
    return value


def _geometry(raw):
    if not isinstance(raw, list) or not 2 <= len(raw) <= 20000:
        raise ValueError("Missing or oversized route geometry.")
    result = []
    for pair in raw:
        if not isinstance(pair, (tuple, list)) or len(pair) != 2:
            raise ValueError("Invalid route geometry.")
        point = coordinates({"latitude": pair[1], "longitude": pair[0]})
        if not point:
            raise ValueError("Invalid route geometry.")
        result.append([point["longitude"], point["latitude"]])
    return result


def _osrm(points, mode, timeout):
    base = os.environ[MODE_ENV[mode]].strip().rstrip("/")
    # The routing profile is determined by the deployed OSRM graph (car vs foot).
    profile = "driving" if mode == "driving" else "foot"
    coords = ";".join(f"{p['longitude']:.6f},{p['latitude']:.6f}" for p in points)
    response = requests.get(
        f"{base}/route/v1/{profile}/{coords}",
        params={"overview": "simplified", "geometries": "geojson", "steps": "false"},
        timeout=timeout,
    )
    response.raise_for_status()
    data = response.json()
    if data.get("code") != "Ok" or not data.get("routes"):
        raise ValueError("No connected route.")
    route = data["routes"][0]
    geometry = route["geometry"]
    if geometry.get("type") != "LineString" or len(route["legs"]) != len(points) - 1:
        raise ValueError("Incomplete route.")
    return {
        "source": "OSRM / OpenStreetMap",
        "distance_m": _number(route["distance"]),
        "duration_s": _number(route["duration"]),
        "geometry": [_geometry(geometry["coordinates"])],
        "legs": [
            {"distance_m": _number(leg["distance"]), "duration_s": _number(leg["duration"])}
            for leg in route["legs"]
        ],
        "note": "Modelled travel time, excluding visits, live traffic and waiting.",
    }


def decode_polyline(encoded):
    if not isinstance(encoded, str) or len(encoded) > 200000:
        raise ValueError("Invalid transit geometry.")
    coords, cursor, lat, lon = [], 0, 0, 0
    while cursor < len(encoded):
        vals = []
        for _ in range(2):
            value, shift = 0, 0
            while True:
                if cursor >= len(encoded) or shift > 30:
                    raise ValueError("Invalid encoded route.")
                char = ord(encoded[cursor]) - 63
                cursor += 1
                if not 0 <= char <= 63:
                    raise ValueError("Invalid encoded route.")
                value |= (char & 31) << shift
                if char < 32:
                    break
                shift += 5
            vals.append(~(value >> 1) if value & 1 else value >> 1)
        lat, lon = lat + vals[0], lon + vals[1]
        coords.append([lon / 100000, lat / 100000])
    return _geometry(coords)


def _transit(points, departure_date, departure_time, timezone, timeout):
    # OTP 2.7+ GTFS GraphQL; each leg respects the previous arrival plus a
    # suggested one-hour visit. The actual visit schedule is not guaranteed.
    at = datetime.fromisoformat(f"{departure_date}T{departure_time}").replace(
        tzinfo=ZoneInfo(timezone)
    )
    legs, lines = [], []
    headers = {}
    if os.getenv("OTP_BEARER_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["OTP_BEARER_TOKEN"]
    for a, b in zip(points, points[1:], strict=False):
        query = """{{ planConnection(
          origin: {{location: {{coordinate: {{latitude: {:f}, longitude: {:f}}}}}}}
          destination: {{location: {{coordinate: {{latitude: {:f}, longitude: {:f}}}}}}}
          dateTime: {{earliestDeparture: "{}"}}
          modes: {{direct: [WALK], transit: {{}}}}
          first: 3
        ) {{ edges {{ node {{ start end duration legs {{ mode distance legGeometry {{ points }} }} }} }} }} }}""".format(
            a["latitude"],
            a["longitude"],
            b["latitude"],
            b["longitude"],
            at.isoformat(timespec="seconds"),
        )
        response = requests.post(
            os.environ["OTP_GRAPHQL_URL"], json={"query": query}, headers=headers, timeout=timeout
        )
        response.raise_for_status()
        data = response.json()
        if data.get("errors"):
            raise ValueError("Transit graph query unavailable.")
        candidates = data["data"]["planConnection"]["edges"]
        # Never present an all-walking result as a public transit route.
        candidate = next(
            (
                e["node"]
                for e in candidates
                if any(leg["mode"] not in {"WALK", "BICYCLE", "CAR"} for leg in e["node"]["legs"])
            ),
            None,
        )
        if not candidate:
            raise ValueError("No public transit service returned for this leg.")
        end = datetime.fromisoformat(candidate["end"])
        elapsed = _number((end - at).total_seconds())
        distance = sum(_number(leg["distance"]) for leg in candidate["legs"])
        for leg in candidate["legs"]:
            lines.append(decode_polyline(leg["legGeometry"]["points"]))
        legs.append(
            {
                "distance_m": distance,
                "duration_s": elapsed,
                "modes": list(dict.fromkeys(leg["mode"] for leg in candidate["legs"])),
                "arrival": end.isoformat(),
            }
        )
        at = (end + timedelta(hours=1)).astimezone(ZoneInfo(timezone))
    return {
        "source": "OpenTripPlanner / GTFS & OpenStreetMap",
        "distance_m": sum(leg["distance_m"] for leg in legs),
        "duration_s": sum(leg["duration_s"] for leg in legs),
        "geometry": lines,
        "legs": legs,
        "note": "Scheduled transit estimates include waiting; assumes a 60-minute visit at each stop. Confirm schedules and opening hours.",
    }


def itinerary_route_data(
    mode, points, departure_date, departure_time="09:00", timezone="", timeout=10
):
    try:
        if mode not in MODE_ENV or not route_modes()[mode]:
            return {"error": "This travel mode is not available yet."}
        if not isinstance(points, list) or not 2 <= len(points) <= 5:
            return {"error": "Choose two to five route points."}
        points = [coordinates(p) for p in points]
        if any(p is None for p in points):
            return {"error": "Invalid route point."}
        if mode == "transit" and not timezone:
            return {"error": "Destination timezone is unavailable for public transport."}
        result = (
            _transit(points, departure_date, departure_time, timezone, timeout)
            if mode == "transit"
            else _osrm(points, mode, timeout)
        )
        return {
            **result,
            "mode": mode,
            "checked_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    except (requests.RequestException, ValueError, KeyError, TypeError, OverflowError, OSError):
        return {"error": "No verified route returned. Try another travel mode or route."}


def route_matrix_data(mode, points, timeout=8):
    """Bounded OSRM duration table for itinerary clustering; no transit approximation."""
    try:
        if mode not in ("driving", "walking") or not route_modes()[mode]:
            return {"error": "Travel-time matrix unavailable."}
        if not 2 <= len(points) <= 10:
            return {"error": "Choose 2–10 matrix points."}
        normalized = [coordinates(p) for p in points]
        if any(p is None for p in normalized):
            return {"error": "Invalid matrix point."}
        base = os.environ[MODE_ENV[mode]].strip().rstrip("/")
        profile = "driving" if mode == "driving" else "foot"
        coords = ";".join(f"{p['longitude']:.6f},{p['latitude']:.6f}" for p in normalized)
        response = requests.get(
            f"{base}/table/v1/{profile}/{coords}",
            params={"annotations": "duration"},
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
        table = data["durations"]
        if (
            data.get("code") != "Ok"
            or len(table) != len(points)
            or any(not isinstance(row, list) or len(row) != len(points) for row in table)
        ):
            raise ValueError("Incomplete matrix.")
        # Complete tables only; disconnected routes trigger geographic fallback.
        table = [[_number(value) for value in row] for row in table]
        return {
            "mode": mode,
            "durations": table,
            "source": "OSRM",
            "checked_at_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        }
    except (requests.RequestException, ValueError, KeyError, TypeError, OverflowError):
        return {"error": "Travel-time matrix unavailable."}
