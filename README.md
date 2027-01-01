# VoyageGraph — Agentic AI Travel Studio

A custom, responsive travel website built with **FastAPI, HTML, CSS, JavaScript,
LangGraph, FastMCP and Groq**. Discover destinations using real licensed
photographs, customize a trip, compare live provider snapshots and inspect the
evidence returned by independent MCP agents.

The browser calls a same-origin JSON API for travel providers and receives no
server-side provider keys. Public map tiles are fetched directly in the browser. The UI is independent of the Python agent layer
and has no Streamlit dependency.

## Quick start (Windows / VS Code)

Clone the current upgrade branch:

```powershell
git clone -b upgrade/travel-studio-mcp-v2 https://github.com/AnshMadanpuriya/AI-Travel-Planning-System-using-LangGraph.git VoyageGraph-V2
cd VoyageGraph-V2
code .
```

Install uv if necessary: `winget install --id astral-sh.uv -e`.

```powershell
uv sync --locked --extra dev
if (!(Test-Path .env)) { Copy-Item .env.example .env }
uv run --locked python frontend.py
```

Open **http://localhost:8000**. The FastAPI interactive API documentation is at
**http://localhost:8000/docs**. On Windows, `run_windows.cmd` also starts the app.
You can browse destinations and use the deterministic planning tools without an
LLM key. To enable live provider results, fill in `.env` with your own credentials:

| Setting | Purpose |
|---|---|
| GROQ_API_KEY | Optional AI draft and refinement; required for free-form CLI |
| SERPAPI_API_KEY | Google Flights, Google Hotels and local places |
| TAVILY_API_KEY | Source-backed destination guidance |
| OSRM_BASE_URL | Authorized/self-hosted OSRM endpoint for driving estimates |
| Open-Meteo | No key; requires network access |

### Itinerary and missing-provider behavior

The planner always returns a structured itinerary with exactly the requested dates.
AI personalization (when enabled) enriches the middle days in small JSON batches;
invalid or truncated responses leave the complete fallback day cards intact.
Arrival and departure days stay flexible. Places found through MCP retain their
source, address and map link when available; other activities are suggestions,
not verified availability. Prices and live options remain in the provider tabs.

OSRM is strictly optional. Leave `OSRM_BASE_URL` blank for flight trips; the road
checkbox and dedicated routing search are disabled until configured. Missing
provider keys produce a skipped status, while request failures have their own
reason and troubleshooting guidance. For development diagnostics, check the server
logs and `/api/health` (configuration only, not connectivity). The public site does
not display the provider configuration dashboard.

Never commit an API key. Forecasts are limited to the provider's returned
horizon, road durations are modelled rather than live traffic, and flight and
hotel prices are search-time snapshots, not booking guarantees.

## Intelligent map-based itinerary

After generating a trip, open **Map & routes** (also linked from the itinerary).
The locally bundled Leaflet map shows numbered daily attractions, an all-days
overview, hotel options with returned coordinates, and a custom map start.
Tap a stop to focus its pin; choose **Enlarge map** for a larger canvas.
Desktop uses a split stop-list/map layout, while mobile puts the map above
the list. Saved trips retain day, mode and selected starting point.

- Nearby attractions are clustered deterministically, with exact ordering of
  up to two sightseeing stops per full day. Arrival/departure remain flexible.
  If a configured OSRM duration table is returned, the algorithm considers
  travel time; otherwise it uses geographic distance. This bounded heuristic
  is not a full-trip global vehicle-routing solver.
- Explicit regular weekly opening ranges are honored where returned by the places
  provider; ambiguous or missing hours are not guessed. Suggested visit times
  are provisional, not holiday-hour guarantees or actual timed reservations.
- **Calculate route** calls the MCP routing tool for the selected day. The
  returned route geometry, per-leg distance and duration are shown on the map.
  Without a configured provider, dotted lines show only straight-line distance;
  travel time remains unavailable. The route is one-way from the chosen
  start through the listed stops (no automatic return to the hotel).

Optional server configuration in `.env`:

| Setting | Purpose |
|---|---|
| `OSRM_BASE_URL` | Authorized car-profile OSRM endpoint |
| `OSRM_WALK_BASE_URL` | Separate authorized foot-profile OSRM endpoint |
| `OTP_GRAPHQL_URL` | OpenTripPlanner 2.7+ GTFS GraphQL endpoint (e.g. your deployment's `/otp/gtfs/v1`) |
| `OTP_BEARER_TOKEN` | Optional server-only authentication for OTP |
| `MAP_TILE_URL` | Authorized public browser raster-tile template, with `{z}/{x}/{y}` |
| `MAP_TILE_ATTRIBUTION` | Additional provider attribution text |

Use transit only in areas and dates covered by the deployed OTP/GTFS feeds.
Each transit leg assumes an hour at the previous visit; schedules may change.
The default OpenStreetMap raster tile service is for policy-compliant,
low-volume interactive use, not a production SLA. Configure an appropriate
authorized tile service for public deployment; tile URLs/keys are public browser
configuration, unlike server-side routing credentials. Respect the
[OSM tile policy](https://operations.osmfoundation.org/policies/tiles/) and
the routing provider's licensing terms. Leaflet's BSD license is bundled
under `web/assets/vendor/leaflet/LICENSE`.

## Smart budget management

Open **Smart budget** after generating a trip. The budget reconciliation node runs
after the MCP flight and hotel searches, so available prices feed the forecast.
Returned search prices are distinct from assumptions: an unclear group airfare
uses a conservative per-traveler calculation, and a nightly rate without a
full-stay price uses the number of nights. Both are visibly marked estimates.
Missing search data is replaced by editable budget allocations, never invented
prices. Hotel occupancy, taxes, baggage and final fares still need verification.

- Set an emergency reserve from 0–50% in the trip form or budget dashboard.
- Compare outbound, return and hotel search options; cheaper returned options
  are suggested when switching would reduce an over-budget projection.
- Edit total trip allowances for food, local transport, activities and other
  costs (including visa, insurance or shopping when relevant).
- Add paid expenses by date and category, in INR or supported foreign currencies.
  Changes save to the existing browser-local trip store and export with the
  saved trip; they do not sync across accounts or devices.
- The projected total sums the greater of planned and recorded expenses for
  each category. Actual spending is not added twice. The reported remaining
  amount subtracts projected costs and the emergency reserve.
- Currency conversion calls the `get_exchange_rate` MCP tool, using [Frankfurter
  reference rates](https://frankfurter.dev/) with effective date and UTC lookup
  time. No API key is needed, but network access is required. The MCP subprocess
  inherits only relevant provider configuration and existing HTTPS proxy/CA
  settings. Reference rates
  do not include card or cash exchange fees. Unavailable rates are not guessed.
  Previous expenses retain their original conversion snapshot.

Existing saved trips without a smart budget snapshot can still be opened; generate
a new plan to use the new dashboard. Run `node --test tests/test_budget_ui.mjs`
for the budget arithmetic tests.

## Website routes

| Route | Function |
|---|---|
| / | Cinematic 21-photo slideshow, destination suggestions, scroll reveals and quick trip form |
| /destinations | 18 curated destinations with locally served real photos, searchable categories and counts |
| /destinations/{slug} | Individual guide and planning links for every catalogue destination |
| /plan | Structured itinerary and evidence-driven budget dashboard, expenses and reserve |
| /flights | Flight search |
| /stays | Accommodation search |
| /experiences | Local place and research search |
| /weather | Weather search |
| /routes | Driving distance / duration |
| /trips | Browser-local saved trips, remove, reopen and export |

The destination catalogue lives in `web/assets/destinations.json`; the browser and route allowlist share it. To add a place, add a unique slug, category metadata and a licensed local JPEG with credit. See [photo credits](docs/PHOTO_CREDITS.md). The website includes only a small photo-information icon on the relevant photo, which opens the individual attribution and license; there is no separate credits page.

The homepage uses native CSS transitions and animations plus a small `home-motion.js` module—no third-party animation CDN. The control-free slideshow automatically transitions every 3 seconds, with a 2-second eased opacity dissolve. Two permanent image layers are used, with the next image decoded before switching and no concurrent zoom animation. It continues rotating even when the hero is hovered, focused, or the OS requests reduced motion; the gentle opacity-only dissolve and photo rotation remain active even under reduced motion. The HTML shell is not cached and the app, motion module and data use a shared content-based asset version, refreshed on server restart. Three additional licensed photographs are described in `web/assets/hero-photos.json`. Search suggestions use the local catalogue while allowing any typed city.

## Architecture

```mermaid
flowchart TD
    WEB["Custom web frontend"] --> API["FastAPI JSON routes"]
    API --> ROUTER["Validated task router"]
    ROUTER --> LG["Parallel LangGraph agent nodes"]
    LG --> MCP["FastMCP stdio client/server"]
    MCP --> PROVIDERS["SerpApi / Tavily / Open-Meteo / OSRM"]
    MCP --> LOCAL["Local itinerary and budget tools"]
    MCP --> EVIDENCE["Evidence reducer"]
    EVIDENCE --> GROQ["Optional Groq itinerary draft"]
    EVIDENCE --> API
    GROQ --> API
    API --> WEB
    CLI["CLI / chat refinement"] --> DYNAMIC["Original dynamic LangGraph agent"]
    DYNAMIC --> MCP
```

Structured searches fan out to dedicated agent tasks, so one failed provider
does not discard other completed results. An optional Groq request composes
a draft from the same evidence. The original free-form CLI and conversational
refinement are preserved.

### MCP tools

- `search_flights`: outbound or reversed return search.
- `search_hotels`: exact check-in and check-out dates.
- `get_weather_forecast`: current weather and available forecast dates.
- `search_destination_guides`: sourced travel research.
- `search_local_places`: attractions, restaurants, parks and museums.
- `get_driving_route`: authorized OSRM road distance/duration.
- `create_itinerary`: deterministic day-by-day skeleton.
- `calculate_trip_budget`: legacy transparent on-trip allowance for CLI.
- `build_smart_trip_budget`: reconcile flight and stay search snapshots with planned costs.
- `get_exchange_rate`: dated reference currency rate with retrieval timestamp.

## Project structure

```text
web_app.py                       FastAPI endpoints and static site hosting
frontend.py                      Local web launcher (Uvicorn)
web/
  index.html                     Semantic app shell and navigation
  assets/
    styles.css                   Original responsive design
    app.js                       Route rendering, forms, result tabs, storage
    photos/                      Licensed Wikimedia Commons photographs
src/travel_planner/
  workspace.py                   Structured parallel agent graph
  agent.py                       Dynamic agent/CLI workflow
  config.py                      Server-side provider configuration
  payloads.py                    Evidence compaction
mcp_server.py                    FastMCP tools and API normalization
main.py                          CLI
tests/                           Offline API, MCP and graph tests
docs/                            Architecture, roadmap and photo credits
```

## Run tests and CLI

```bash
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
node --check web/assets/app.js
uv run --locked python main.py "Plan a 5-day trip from Indore to Jaipur"
```

The app is intended for local development. Browser-local trip storage is not an
account database; users can export and remove plans. Public deployment should
add authentication, quotas, request size limits, persistent storage and
production monitoring. No booking or payment functionality exists.

See [implementation roadmap](docs/WORKSPACE_UPGRADE.md) and
[photo licenses and attribution](docs/PHOTO_CREDITS.md).

Code: MIT. Photographs: their individual Creative Commons licenses.
