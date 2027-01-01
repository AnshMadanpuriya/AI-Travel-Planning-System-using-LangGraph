"""Evidence-driven travel budget. Monetary calculations use integer INR paise."""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

VERSION = 1
GROUPS = ("outbound", "return", "stays")
CATEGORIES = ("flights", "hotels", "food", "transport", "sightseeing", "other")
# Allocations are targets, not market prices. Never re-label them as quotes.
WEIGHTS = {
    "outbound": 1750,
    "return": 1750,
    "stays": 3000,
    "food": 1500,
    "transport": 1000,
    "sightseeing": 1000,
    "other": 0,
}


def decimal_number(value: Any) -> Decimal | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = Decimal(str(value))
    except (InvalidOperation, ValueError):
        return None
    return number if number.is_finite() else None


def to_paise(value: Any) -> int | None:
    number = decimal_number(value)
    if number is None or not 0 < number <= 1_000_000_000:
        return None
    paise = int((number * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return paise if paise > 0 else None


def short_text(value: Any, default: str = "", limit: int = 160) -> str:
    return str(value or default)[:limit]


def list_rows(value: Any) -> list[dict]:
    return [row for row in value[:5] if isinstance(row, dict)] if isinstance(value, list) else []


def search_options(group: str, evidence: list[dict], days: int, travelers: int) -> dict:
    agent = {"outbound": "Outbound", "return": "Return", "stays": "Stays"}[group]
    tool = "search_hotels" if group == "stays" else "search_flights"
    data = next(
        (
            item.get("result") or {}
            for item in evidence
            if isinstance(item, dict)
            and item.get("agent") == agent
            and item.get("tool") == tool
            and item.get("status") == "success"
            and isinstance(item.get("result"), dict)
        ),
        {},
    )
    options = []
    source = short_text(data.get("source"))
    checked = short_text(data.get("checked_at_utc"))
    # Only accept normalized, currency-matched snapshots from the requested party.
    if (
        data.get("data_type") == "live_search_snapshot"
        and data.get("currency") == "INR"
        and data.get("adults") == travelers
        and source
        and checked
    ):
        for i, row in enumerate(list_rows(data.get("hotels" if group == "stays" else "offers"))):
            if group == "stays":
                label = short_text(row.get("name"), f"Stay option {i + 1}")
                quoted = to_paise(row.get("total_rate_value"))
                if quoted is not None:
                    total = quoted
                    basis = "Full-stay search total; verify occupancy, rooms and final fees."
                    kind = "search_price"
                else:
                    quoted = to_paise(row.get("nightly_rate_value"))
                    if quoted is None:
                        continue
                    nights = days - 1
                    total = quoted * nights
                    basis = f"Nightly search rate × {nights} nights; final stay total is estimated."
                    kind = "search_estimate"
                extra = f"{days - 1} nights · {travelers} travelers requested"
            else:
                quoted = to_paise(row.get("price_inr"))
                if quoted is None:
                    continue
                airlines = row.get("airlines")
                names = (
                    ", ".join(str(a) for a in airlines[:4] if a)
                    if isinstance(airlines, list)
                    else ""
                )
                label = short_text(names, f"Flight option {i + 1}")
                scope = row.get("price_scope")
                if travelers == 1 or scope in {"party", "total_for_party"}:
                    total = quoted
                    kind = "search_price"
                    basis = (
                        "Returned fare for the requested search; confirm final fare and baggage."
                    )
                else:
                    total = quoted * travelers
                    kind = "search_estimate"
                    basis = (
                        f"Returned fare × {travelers} travelers. Conservative estimate; "
                        "provider passenger-price scope must be confirmed."
                    )
                stops = row.get("stops")
                stop_text = (
                    f"{stops} stop{'s' if stops != 1 else ''}"
                    if isinstance(stops, int) and 0 <= stops <= 10
                    else "Stops unverified"
                )
                duration = row.get("duration_minutes")
                extra = stop_text + (
                    f" · {duration // 60}h {duration % 60}m"
                    if isinstance(duration, int) and 0 < duration <= 10080
                    else ""
                )
            options.append(
                {
                    "id": f"{group}-{i}",
                    "label": label,
                    "detail": extra,
                    "quote_paise": quoted,
                    "amount_paise": total,
                    "kind": kind,
                    "basis": basis,
                }
            )
    return {
        "id": group,
        "source": source if options else None,
        "checked_at_utc": checked if options else None,
        "options": options,
        "selected_id": options[0]["id"] if options else None,
    }


def build_smart_budget(
    budget_inr: int, reserve_percent: int, days: int, travelers: int, evidence: list[dict]
) -> dict:
    """Build a reproducible initial forecast after travel searches have completed."""
    if not 1 <= budget_inr <= 10_000_000 or not 0 <= reserve_percent <= 50:
        raise ValueError("Invalid budget or emergency reserve.")
    if not 2 <= days <= 30 or not 1 <= travelers <= 9:
        raise ValueError("Invalid trip length or traveler count.")
    target = budget_inr * 100
    reserve = target * reserve_percent // 100
    spendable = target - reserve
    allowances = {key: spendable * weight // 10_000 for key, weight in WEIGHTS.items()}
    allowances["sightseeing"] += spendable - sum(allowances.values())
    groups = [search_options(group, evidence, days, travelers) for group in GROUPS]
    selected = {
        group["id"]: group["options"][0]["amount_paise"]
        if group["options"]
        else allowances[group["id"]]
        for group in groups
    }
    planned = {
        "flights": selected["outbound"] + selected["return"],
        "hotels": selected["stays"],
        **{key: allowances[key] for key in ("food", "transport", "sightseeing", "other")},
    }
    total = sum(planned.values())
    missing = [group["id"] for group in groups if not group["options"]]
    return {
        "version": VERSION,
        "currency": "INR",
        "target_paise": target,
        "reserve_percent": reserve_percent,
        "reserve_paise": reserve,
        "spendable_paise": spendable,
        "allowances_paise": allowances,
        "groups": groups,
        "planned_paise": planned,
        "planned_total_paise": total,
        "remaining_paise": spendable - total,
        "missing_searches": missing,
        "note": "Unpriced categories use editable budget allocations, not travel price estimates. Search prices are snapshots, not booking confirmations.",
    }
