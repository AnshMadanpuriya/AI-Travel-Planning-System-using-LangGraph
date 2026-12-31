"""VoyageGraph travel workspace — structured snapshots and conversational refinement."""

from __future__ import annotations

import copy
import json
import os
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from travel_planner import plan_trip_sync  # noqa: E402
from travel_planner.config import Settings  # noqa: E402
from travel_planner.workspace import (  # noqa: E402
    Task,
    TripBrief,
    fetch_evidence_sync,
    synthesize_itinerary_sync,
    trip_tasks,
)

st.set_page_config(page_title="VoyageGraph | Trip studio", page_icon="✦", layout="wide")
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Playfair+Display:wght@600;700&display=swap');
    .stApp {background:#f7f7f2;color:#21392e;font-family:'DM Sans',sans-serif;}
    .block-container {max-width:1250px;padding-top:2rem;padding-bottom:4rem;}
    [data-testid="stSidebar"] {background:#e9eee5;border-right:1px solid #d7ded2;}
    [data-testid="stSidebar"] [data-testid="stMarkdownContainer"] {color:#244335;}
    h1,h2,h3 {color:#21392e;letter-spacing:-.035em;}
    .masthead {background:#133b2e;padding:clamp(1.5rem,4vw,3.4rem);
        border-radius:22px;color:#f7f4e8;margin-bottom:1.7rem;}
    .masthead h1 {color:#f7f4e8;font-family:'Playfair Display',Georgia,serif;
        font-size:clamp(2.2rem,5vw,4.4rem);font-weight:600;line-height:1.08;
        max-width:780px;margin:.3rem 0 .8rem;}
    .masthead p {max-width:650px;color:#d5e6d8;font-size:1.06rem;margin:0;}
    .masthead .kicker {font-size:.76rem;letter-spacing:.15em;text-transform:uppercase;color:#c8d9ae;}
    [data-testid="stForm"],[data-testid="stVerticalBlockBorderWrapper"] {
        background:#fff;border:1px solid #dce2d7;border-radius:16px;}
    [data-testid="stForm"] {padding:1rem 1.2rem;}
    button[kind="primary"],[data-testid="stFormSubmitButton"] button {
        background:#286044 !important;color:white!important;border:0!important;border-radius:10px!important;}
    [data-testid="stMetric"] {background:#fff;border:1px solid #dce2d7;padding:1rem;border-radius:14px;}
    [data-testid="stDataFrame"] {border-radius:10px;}
    .stTabs [data-baseweb="tab-list"] {gap:18px;}
    .stTabs [data-baseweb="tab"] {font-weight:600;}
    </style>
    """,
    unsafe_allow_html=True,
)
settings = Settings.from_env()
today = date.today()
for name, default in {
    "active_trip": None,
    "saved_trips": [],
    "live_results": {},
    "refinements": [],
}.items():
    if name not in st.session_state:
        st.session_state[name] = default


def hero(title: str, subtitle: str) -> None:
    # All supplied copy is a static application constant, never provider or user HTML.
    st.markdown(
        f'<div class="masthead"><div class="kicker">VoyageGraph · Travel studio</div>'
        f"<h1>{title}</h1><p>{subtitle}</p></div>",
        unsafe_allow_html=True,
    )


def label(value) -> str:
    return str(value) if value is not None and value != "" else "Not provided"


def money(value) -> str:
    return f"₹{value:,.0f}" if isinstance(value, (int, float)) else label(value)


def source_caption(data: dict) -> None:
    if data.get("source"):
        st.caption(f"{data['source']} · Checked: {label(data.get('checked_at_utc'))}")
    note = data.get("verification_note") or data.get("note")
    if note:
        st.caption(note)


def safe_link(url) -> bool:
    if not isinstance(url, str):
        return False
    try:
        parsed = urlsplit(url)
        return parsed.scheme == "https" and bool(parsed.hostname) and not parsed.username
    except ValueError:
        return False


def render_evidence(item: dict) -> None:
    data = item["result"]
    if item["status"] != "success":
        st.warning(data.get("error", "No results verified."))
        return
    source_caption(data)
    if item["tool"] == "search_flights":
        for offer in data.get("offers", []):
            with st.container(border=True):
                left, right = st.columns([3, 1])
                left.write(
                    "**" + ", ".join(offer.get("airlines") or ["Airline not provided"]) + "**"
                )
                start, end = offer.get("departure") or {}, offer.get("arrival") or {}
                left.write(f"{label(start.get('id'))} → {label(end.get('id'))}")
                left.caption(
                    f"{label(start.get('time'))} → {label(end.get('time'))} · "
                    f"{label(offer.get('stops'))} stops · {label(offer.get('duration_minutes'))} min"
                )
                right.metric("Reported fare", money(offer.get("price_inr")))
        if not data.get("offers"):
            st.info("No flight offers returned for these dates.")
    elif item["tool"] == "search_hotels":
        for hotel in data.get("hotels", []):
            with st.container(border=True):
                left, right = st.columns([3, 1])
                left.subheader(label(hotel.get("name")))
                left.caption(
                    f"Rating: {label(hotel.get('rating'))} · Reviews: {label(hotel.get('reviews'))}"
                )
                left.write(", ".join(hotel.get("amenities") or []) or "Amenities not provided.")
                right.metric("Nightly rate", label(hotel.get("nightly_rate")))
                right.caption(f"Total: {label(hotel.get('total_rate'))}")
        if not data.get("hotels"):
            st.info("No hotel offers returned for these dates.")
    elif item["tool"] == "get_weather_forecast":
        location = data.get("location", {})
        st.subheader(f"{label(location.get('name'))}, {label(location.get('country'))}")
        current = data.get("current") or {}
        if current:
            st.metric("Current temperature", f"{label(current.get('temperature_2m'))} °C")
        forecast = data.get("forecast") or []
        if forecast:
            st.dataframe(forecast, hide_index=True, use_container_width=True)
        else:
            st.info("No forecast dates returned.")
    elif item["tool"] == "search_destination_guides":
        for result in data.get("results", []):
            with st.container(border=True):
                st.subheader(label(result.get("title")))
                st.text(label(result.get("snippet")))
                if safe_link(result.get("url")):
                    st.link_button("Read source", result["url"])
        if not data.get("results"):
            st.info("No research results returned.")
    elif item["tool"] == "search_local_places":
        points = []
        for place in data.get("places", []):
            with st.container(border=True):
                st.subheader(label(place.get("name")))
                st.write(label(place.get("address")))
                st.caption(
                    f"Rating: {label(place.get('rating'))} · Reviews: {label(place.get('reviews'))}"
                )
            coords = place.get("coordinates") or {}
            lat, lon = coords.get("latitude"), coords.get("longitude")
            if isinstance(lat, (int, float)) and isinstance(lon, (int, float)):
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    points.append({"lat": lat, "lon": lon})
        if points:
            st.map(points)
        if not data.get("places"):
            st.info("No places returned.")
    elif item["tool"] == "get_driving_route":
        start, end = data["origin"], data["destination"]
        a, b = st.columns(2)
        a.metric("Road distance", f"{data['distance_km']} km")
        b.metric("Modelled duration", f"{data['duration_minutes']} min")
        st.map([{"lat": p["latitude"], "lon": p["longitude"]} for p in (start, end)])
        st.caption("Map shows endpoints, not turn-by-turn route geometry.")
    elif item["tool"] == "create_itinerary":
        st.info("Editable planning skeleton — not a confirmed attraction schedule.")
        for day in data.get("itinerary", []):
            with st.expander(f"Day {day['day']} · {day['theme']}", expanded=day["day"] == 1):
                for slot in ("morning", "afternoon", "evening"):
                    st.write(f"**{slot.title()}** · {day[slot]}")
    elif item["tool"] == "calculate_trip_budget":
        st.metric("Estimated on-trip allocation", money(data.get("on_trip_budget_inr")))
        split = data.get("suggested_split_inr", {})
        if split:
            st.bar_chart(
                [{"Category": k.replace("_", " "), "INR": v} for k, v in split.items()],
                x="Category",
                y="INR",
            )
            st.dataframe(
                [
                    {"Category": key.replace("_", " ").title(), "INR": value}
                    for key, value in split.items()
                ],
                hide_index=True,
                use_container_width=True,
            )
        st.caption("Excludes: " + ", ".join(data.get("excludes", [])))
    else:
        st.json(data)


def display_trip(record: dict) -> None:
    brief, evidence = record["brief"], record["evidence"]
    st.header(brief.destination)
    st.caption(
        f"{brief.origin} → {brief.destination} · {brief.departure:%d %b} – {brief.return_date:%d %b %Y}"
    )
    a, b, c = st.columns(3)
    a.metric("Trip length", f"{brief.days} days")
    b.metric("Total target budget", money(brief.budget_inr))
    c.metric(
        "MCP calls completed", f"{sum(x['status'] == 'success' for x in evidence)}/{len(evidence)}"
    )
    if any(x["status"] != "success" for x in evidence):
        st.warning(
            "Some sources are unavailable. Successful results are retained; no missing prices are invented."
        )
    itinerary, travel, explore, budget, trace = st.tabs(
        ["Itinerary", "Flights & stays", "Explore & weather", "Budget & routes", "MCP evidence"]
    )
    groups = [
        (itinerary, {"Itinerary"}),
        (travel, {"Outbound", "Return", "Stays"}),
        (explore, {"Weather", "Discovery", "Places"}),
        (budget, {"Budget", "Route"}),
    ]
    for tab, agents in groups:
        with tab:
            if "Itinerary" in agents and record.get("draft"):
                st.markdown("#### Personalized AI draft")
                st.markdown(record["draft"])
            if "Budget" in agents:
                st.caption(
                    "Planning assumption: 65% of target budget allocated on-trip; remaining budget is not a verified fare."
                )
            for item in evidence:
                if item["agent"] in agents:
                    st.markdown(f"#### {item['agent']}")
                    render_evidence(item)
    with trace:
        for item in evidence:
            with st.expander(f"{item['agent']} · {item['status']} · {item['elapsed_seconds']}s"):
                st.code(item["tool"])
                st.json(item["arguments"])
                st.json(item["result"], expanded=False)
    st.download_button(
        "Export trip and evidence (JSON)",
        json.dumps(
            {
                "brief": brief.query(),
                "evidence": evidence,
                "draft": record.get("draft"),
                "refinements": record.get("refinements", []),
            },
            ensure_ascii=False,
            indent=2,
            default=str,
        ),
        "voyagegraph-trip.json",
        mime="application/json",
        key=f"export_{record['id']}",
    )


with st.sidebar:
    st.title("VoyageGraph")
    st.caption("Plan with source-backed data.")
    page = st.radio(
        "Workspace",
        [
            "Trip studio",
            "Explore",
            "Flights",
            "Stays",
            "Weather",
            "Road routes",
            "Saved trips",
            "System",
        ],
        label_visibility="collapsed",
    )
    st.divider()
    st.markdown("**Provider configuration**")
    for service, ready in settings.capability_status().items():
        st.caption(f"{'Configured' if ready else 'Key missing'} · {service}")
    st.caption(f"{'Configured' if os.getenv('OSRM_BASE_URL') else 'Not configured'} · Road routes")
    st.caption("Configuration status is not a live health check.")

if page == "Trip studio":
    hero(
        "Make the journey yours.",
        "Build a trip around your dates, interests and budget, then compare fresh travel evidence in one workspace.",
    )
    with st.form("trip"):
        st.subheader("Your trip brief")
        a, b = st.columns(2)
        origin = a.text_input("Departure city", "Indore", max_chars=120)
        destination = b.text_input("Destination", "Goa", max_chars=120)
        a, b, c = st.columns([1, 1, 0.7])
        departure = a.date_input("Depart", today + timedelta(days=7), min_value=today)
        end = b.date_input("Return", today + timedelta(days=11), min_value=today)
        travelers = c.number_input("Travelers", 1, 9, 2)
        a, b = st.columns(2)
        total = a.number_input("Total target budget (INR)", 1000, 10_000_000, 80_000, step=1000)
        pace = b.selectbox("Travel pace", ["Balanced", "Relaxed", "Active"])
        interests = st.multiselect(
            "What do you enjoy?",
            [
                "Nature",
                "Local food",
                "Culture",
                "Beaches",
                "History",
                "Museums",
                "Shopping",
                "Photography",
            ],
            default=["Nature", "Local food"],
        )
        notes = st.text_area(
            "Additional preferences",
            max_chars=1000,
            placeholder="E.g. vegetarian meals, accessible places",
        )
        road = st.checkbox("Also compare a road route (requires configured OSRM)")
        ai_draft = st.checkbox(
            "Create personalized AI itinerary using fetched evidence",
            value=bool(settings.groq_api_key),
            disabled=not bool(settings.groq_api_key),
        )
        create = st.form_submit_button("Build my trip", use_container_width=True)
    if create:
        try:
            brief = TripBrief(
                origin,
                destination,
                departure,
                end,
                int(travelers),
                int(total),
                ", ".join(interests) or "Sightseeing",
                pace,
                notes,
                road,
            )
            tasks = trip_tasks(brief)
        except ValueError as error:
            st.error(str(error))
        else:
            with st.spinner("Independent LangGraph agents are checking MCP sources…"):
                evidence = fetch_evidence_sync(tasks)
            draft = None
            if ai_draft:
                with st.spinner("Writing a personalized itinerary from the evidence…"):
                    try:
                        draft = synthesize_itinerary_sync(brief, evidence)
                    except Exception:
                        st.warning(
                            "AI draft unavailable. The source-backed results are still available."
                        )
            st.session_state.active_trip = {
                "brief": brief,
                "evidence": evidence,
                "id": uuid.uuid4().hex,
                "refinements": [],
                "draft": draft,
            }
    record = st.session_state.active_trip
    if record:
        st.divider()
        display_trip(record)
        if st.button("Save trip in this session", use_container_width=True):
            st.session_state.saved_trips = [
                x for x in st.session_state.saved_trips if x["id"] != record["id"]
            ] + [copy.deepcopy(record)]
            st.success("Saved for this browser session.")
        st.subheader("Refine with the AI planner")
        st.caption(
            "Optional Groq-powered conversational planner; may perform additional MCP searches."
        )
        for update in record["refinements"]:
            st.write("**You:** " + update["question"])
            st.markdown(update["answer"])
        with st.form("refine", clear_on_submit=True):
            question = st.text_input("What would you change?", max_chars=600)
            ask = st.form_submit_button("Refine plan", disabled=not bool(settings.groq_api_key))
        if ask and question.strip():
            history = [{"role": "user", "content": record["brief"].query()}]
            for update in record["refinements"]:
                history.extend(
                    [
                        {"role": "user", "content": update["question"]},
                        {"role": "assistant", "content": update["answer"]},
                    ]
                )
            with st.spinner("Checking your refinement…"):
                try:
                    result = plan_trip_sync(question, history=history)
                except Exception:
                    st.error("AI refinement unavailable. Existing trip evidence is unchanged.")
                else:
                    record["refinements"].append(
                        {
                            "question": question,
                            "answer": result.answer,
                            "evidence": result.tool_trace,
                            "partial": result.partial,
                        }
                    )
                    st.rerun()
elif page == "Saved trips":
    st.header("Saved trips")
    st.caption("Stored only in this browser session. Export JSON to keep a permanent copy.")
    if not st.session_state.saved_trips:
        st.info("Create and save a trip from Trip studio first.")
    else:
        for record in st.session_state.saved_trips:
            with st.expander(f"{record['brief'].destination} · {record['brief'].days} days"):
                display_trip(record)
elif page == "System":
    st.header("Agent architecture")
    st.markdown(
        """
        Trip brief → validated task router → parallel LangGraph agent nodes → FastMCP client
        → MCP server → external providers → evidence reducer → travel workspace.

        Structured searches do not require an LLM. Optional conversational refinement uses
        the original bounded Groq/LangGraph workflow. Prices, schedules and availability
        are provider snapshots, not bookings. No trip data is sent to an LLM unless an AI draft or refinement is requested.
        """
    )
    st.table(
        [
            {"Agent": "Flights / stays / places", "Provider": "SerpApi", "Key": "SERPAPI_API_KEY"},
            {"Agent": "Weather", "Provider": "Open-Meteo", "Key": "None"},
            {"Agent": "Discovery", "Provider": "Tavily", "Key": "TAVILY_API_KEY"},
            {
                "Agent": "Road routes",
                "Provider": "Authorized OSRM instance",
                "Key": "OSRM_BASE_URL",
            },
            {
                "Agent": "Budget / itinerary",
                "Provider": "Deterministic MCP functions",
                "Key": "None",
            },
            {"Agent": "Conversational refinement", "Provider": "Groq", "Key": "GROQ_API_KEY"},
        ]
    )
else:
    st.header(page)
    st.caption("Search a live provider independently of the full trip workflow.")
    tasks = []
    with st.form(f"search_{page}"):
        if page == "Flights":
            a, b = st.columns(2)
            origin = a.text_input("Origin", "Indore")
            dest = b.text_input("Destination", "Goa")
            depart = a.date_input("Departure", today + timedelta(days=7), min_value=today)
            adults = b.number_input("Adults", 1, 9, 1)
            tasks = [
                Task(
                    "Flights",
                    "search_flights",
                    {
                        "origin": origin,
                        "destination": dest,
                        "departure_date": str(depart),
                        "adults": int(adults),
                    },
                )
            ]
        elif page == "Stays":
            dest = st.text_input("Destination", "Goa")
            a, b = st.columns(2)
            check_in = a.date_input("Check-in", today + timedelta(days=7), min_value=today)
            check_out = b.date_input("Check-out", today + timedelta(days=11), min_value=today)
            adults = a.number_input("Adults", 1, 9, 2)
            max_price = b.number_input("Max nightly price (₹; 0 = any)", 0, 1_000_000, 0)
            tasks = [
                Task(
                    "Stays",
                    "search_hotels",
                    {
                        "destination": dest,
                        "check_in_date": str(check_in),
                        "check_out_date": str(check_out),
                        "adults": int(adults),
                        "max_price_per_night_inr": int(max_price),
                    },
                )
            ]
        elif page == "Explore":
            dest = st.text_input("Destination", "Goa")
            category = st.selectbox("Category", ["attractions", "restaurants", "parks", "museums"])
            tasks = [
                Task("Places", "search_local_places", {"destination": dest, "category": category}),
                Task(
                    "Discovery",
                    "search_destination_guides",
                    {"query": f"{category} in {dest}: visitor information and opening hours"},
                ),
            ]
        elif page == "Weather":
            dest = st.text_input("City", "Goa")
            tasks = [Task("Weather", "get_weather_forecast", {"city": dest})]
        elif page == "Road routes":
            a, b = st.columns(2)
            origin = a.text_input("Origin", "Indore")
            dest = b.text_input("Destination", "Bhopal")
            tasks = [Task("Route", "get_driving_route", {"origin": origin, "destination": dest})]
        submit = st.form_submit_button("Search live data", use_container_width=True)
    if submit:
        with st.spinner("Calling the MCP server…"):
            st.session_state.live_results[page] = fetch_evidence_sync(tasks)
    for item in st.session_state.live_results.get(page, []):
        st.subheader(item["agent"])
        render_evidence(item)
