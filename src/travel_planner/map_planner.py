"""Deterministic geographic planning; route distances come only from routing providers."""

from __future__ import annotations

import math
import re
from datetime import date
from itertools import permutations

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def coordinates(raw):
    if not isinstance(raw, dict):
        return None
    try:
        lat, lon = float(raw["latitude"]), float(raw["longitude"])
        if math.isfinite(lat) and math.isfinite(lon) and -90 <= lat <= 90 and -180 <= lon <= 180:
            return {"latitude": lat, "longitude": lon}
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return None


def haversine(a, b):
    lat1, lat2 = map(math.radians, (a["latitude"], b["latitude"]))
    dlat, dlon = lat2 - lat1, math.radians(b["longitude"] - a["longitude"])
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 6371.0088 * 2 * math.asin(math.sqrt(min(1, max(0, h))))


def _minutes(value):
    m = re.fullmatch(r"(\d{1,2})(?::(\d{2}))?\s*([ap]m)?", value.strip(), re.I)
    if not m:
        return None
    h, minute, meridiem = int(m[1]), int(m[2] or 0), m[3]
    if (
        minute > 59
        or (meridiem and not 1 <= h <= 12)
        or (not meridiem and (h > 24 or h == 24 and minute))
    ):
        return None
    if not meridiem and m[2] is None:
        return None
    if meridiem:
        h = h % 12 + (12 if meridiem.lower() == "pm" else 0)
    return h * 60 + minute


def weekly_hours(raw):
    """Only parse explicit full ranges. Never infer missing/ambiguous opening hours."""
    if not isinstance(raw, dict):
        return {}
    result = {}
    for key, value in raw.items():
        day = str(key).lower()
        if day not in WEEKDAYS or not isinstance(value, str):
            continue
        value = value.replace("\u202f", " ").replace("\xa0", " ").strip().lower()
        if value == "closed":
            result[day] = []
            continue
        if value == "open 24 hours":
            result[day] = [[0, 1440]]
            continue
        ranges = []
        for part in value.split(","):
            pair = re.split(r"\s*[–—-]\s*|\s+to\s+", part.strip())
            if len(pair) != 2:
                break
            start, end = map(_minutes, pair)
            # Overnight or ambiguous ranges are deliberately not trusted.
            if start is None or end is None or not 0 <= start < end <= 1440:
                break
            ranges.append([start, end])
        else:
            result[day] = sorted(ranges)
    return result


def _visit_start(place, day, slot):
    """Return a suggested 60-minute window, None when known closed/no fit."""
    ranges = (place.get("weekly_hours") or {}).get(WEEKDAYS[day.weekday()])
    lo, hi = ((9 * 60, 12 * 60), (13 * 60, 18 * 60))[slot]
    if ranges is None:
        return (lo + 60, "unknown")
    for start, end in ranges:
        at = max(lo, start)
        if at + 60 <= min(hi, end):
            return (at, "weekly")
    return None


def hotels_from_evidence(evidence):
    hotels = []
    for item in evidence:
        if item.get("status") != "success" or item.get("tool") != "search_hotels":
            continue
        result = item["result"]
        for i, row in enumerate(result.get("hotels", [])):
            point = coordinates(row.get("coordinates"))
            if point and row.get("name"):
                hotels.append(
                    {
                        "id": f"stays-{i}",
                        "name": str(row["name"])[:150],
                        "coordinates": point,
                        "source": result.get("source", "Hotel search"),
                    }
                )
        break
    return hotels


def optimize_assignments(places, dates, base=None, travel_cost=None):
    """Greedy geographic clusters, exact two-stop order, deterministic tie breaks.

    Only two sightseeing slots per full day. Respect reliable weekly windows;
    prioritize located stops and group nearest eligible neighbors; no invented ETAs.
    """
    cost = travel_cost or haversine
    remaining = list(places)
    assignments = []
    for day in dates:
        choice = [None, None]
        eligible = [
            p for p in remaining if any(_visit_start(p, day, s) is not None for s in (0, 1))
        ]
        located = [p for p in eligible if coordinates(p.get("coordinates"))]
        # Anchor each day around the earliest still-eligible provider result.
        # Among pairs containing that seed, minimize inter-stop distance first,
        # then total travel cost from the hotel, then preserve provider order.
        seed = located[0] if located else None
        pairs = []
        if seed:
            for a, b in permutations(located, 2):
                if seed["id"] not in {a["id"], b["id"]}:
                    continue
                if _visit_start(a, day, 0) is None or _visit_start(b, day, 1) is None:
                    continue
                ap, bp = coordinates(a["coordinates"]), coordinates(b["coordinates"])
                pairs.append(
                    (
                        min(cost(ap, bp), cost(bp, ap)),
                        cost(ap, bp) + (cost(base, ap) if base else 0),
                        located.index(a),
                        located.index(b),
                        a,
                        b,
                    )
                )
        if pairs:
            _, _, _, _, choice[0], choice[1] = min(pairs, key=lambda p: p[:4])
        else:
            for slot in (0, 1):
                choice[slot] = next(
                    (
                        p
                        for p in located + eligible
                        if p not in choice and _visit_start(p, day, slot) is not None
                    ),
                    None,
                )
        for p in choice:
            if p is not None:
                remaining.remove(p)
        assignments.append(choice)
    return assignments, remaining


def _clock(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def matrix_points(places, evidence):
    hotels = hotels_from_evidence(evidence)
    points = ([hotels[0]["coordinates"]] if hotels else []) + [
        p for place in places if (p := coordinates(place.get("coordinates"))) is not None
    ]
    unique = list({(p["latitude"], p["longitude"]): p for p in points}.values())
    return unique if 2 <= len(unique) <= 10 else []


def map_plan(brief, draft, evidence, places, matrix=None):
    """Finalize map and day cards from the same optimized stop assignment."""
    hotels = hotels_from_evidence(evidence)
    center, timezone = None, None
    for item in evidence:
        if item.get("tool") == "get_weather_forecast" and item.get("status") == "success":
            location = item["result"].get("location") or {}
            center, timezone = coordinates(location), location.get("timezone")
            break
    base = hotels[0]["coordinates"] if hotels else None
    days = draft["days"]
    dates = [date.fromisoformat(d["date"]) for d in days[1:-1]]
    travel_cost = None
    matrix_mode = None
    if matrix:
        points = matrix_points(places, evidence)
        table = matrix.get("durations")
        if (
            points
            and isinstance(table, list)
            and len(table) == len(points)
            and all(
                isinstance(row, list)
                and len(row) == len(points)
                and all(isinstance(v, (int, float)) and math.isfinite(v) and v >= 0 for v in row)
                for row in table
            )
        ):
            indexes = {(p["latitude"], p["longitude"]): i for i, p in enumerate(points)}

            def travel_cost(a, b):
                return table[indexes[(a["latitude"], a["longitude"])]][
                    indexes[(b["latitude"], b["longitude"])]
                ]

            matrix_mode = matrix.get("mode")
    assignments, remaining = optimize_assignments(places, dates, base, travel_cost)
    # Keep AI wording only when it corresponds to the assigned place. Generic
    # suggestions and AI evening activities stay intact unless they named a
    # place assigned to another day.
    map_days = []
    for idx, day in enumerate(days):
        stops = []
        unlocated = []
        if 0 < idx < len(days) - 1:
            assigned = assignments[idx - 1]
            for slot, place in enumerate(assigned):
                row = day["activities"][slot]
                if place:
                    point = coordinates(place.get("coordinates"))
                    same = (row.get("place") or {}).get("id") == place["id"]
                    row.update(
                        title=place["name"],
                        place=place,
                        detail=row["detail"]
                        if same
                        else "Suggested visit; confirm access before you go.",
                    )
                    at, status = _visit_start(place, dates[idx - 1], slot)
                    hours = (place.get("weekly_hours") or {}).get(
                        WEEKDAYS[dates[idx - 1].weekday()]
                    )
                    stop = {
                        **place,
                        "coordinates": point,
                        "slot": row["slot"],
                        "suggested_start": _clock(at),
                        "opening_status": status,
                        "opening_windows": [[_clock(a), _clock(b)] for a, b in hours]
                        if hours is not None
                        else None,
                    }
                    (stops if point else unlocated).append(stop)
                elif row.get("place"):
                    row.update(
                        title="Explore at your own pace",
                        place=None,
                        detail="Choose a nearby activity after checking availability.",
                    )
            evening = day["activities"][2]
            if evening.get("place"):
                evening.update(
                    title="Unwind nearby", place=None, detail="Leave time for a meal or rest."
                )
            if stops:
                day["title"] = f"Explore {stops[0]['name']}"[:85]
        map_days.append(
            {
                "day": day["day"],
                "date": day["date"],
                "title": day["title"],
                "stops": stops,
                "unlocated": unlocated,
            }
        )
    if not center:
        center = base or next((p["coordinates"] for d in map_days for p in d["stops"]), None)
    return {
        "version": 1,
        "center": center,
        "timezone": timezone,
        "hotels": hotels,
        "default_base_id": hotels[0]["id"] if hotels else None,
        "days": map_days,
        "unscheduled": [{"id": p["id"], "name": p["name"]} for p in remaining],
        "algorithm": "Travel-time clustering" if matrix_mode else "Geographic clustering",
        "optimization_mode": matrix_mode,
    }
