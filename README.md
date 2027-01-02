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
| SERPAPI_API_KEY | Google Flights, Google Hotels, local places and alternate city driving routes |
| TAVILY_API_KEY | Source-backed destination guidance |
| OSRM_BASE_URL | Authorized/self-hosted OSRM endpoint for driving estimates |
| Open-Meteo | Key-free noncommercial demo access; licensed endpoint/key for commercial deployments |

### Preview on a phone (temporary)

With the local server still running, install Cloudflare's tunnel client once:

```powershell
winget install --id Cloudflare.cloudflared -e
```

Open another VS Code terminal (restart VS Code after installing if the executable
is not found) and run:

```powershell
cloudflared tunnel --url http://127.0.0.1:8000
```

Open the generated HTTPS `trycloudflare.com` URL on the phone. It is temporary,
changes on restart, and only works while both processes run. Anyone with the
link can access the preview: use test data, do not share it publicly or use
private accounts or paid search APIs on an uncontrolled preview. For a private
preview, use VS Code's Ports view with default private visibility (sign-in is
required on the receiving device). See [Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/)
and [VS Code port forwarding](https://code.visualstudio.com/docs/debugtest/port-forwarding/).
This is not production hosting.

### Itinerary and missing-provider behavior

The planner always returns a structured itinerary with exactly the requested dates.
The planner displays a suggested schedule immediately while the configured live-search
agents finish in parallel. The full plan replaces that preview when the search finishes.
A session allows up to 70 seconds by default, not a fixed delay; completed results
are retained if a provider fails. Older values below 65 seconds are raised to 65
to give multi-step flight searches sufficient time. The provider HTTP timeout
(`REQUEST_TIMEOUT_SECONDS`) is no longer shortened by the trip planner.
Outbound and return flight agents share the same in-flight city/airport lookups.
Budget reconciliation waits only for flight/hotel price searches, not unrelated agents.
If its MCP call cannot finish, the identical deterministic budget calculation runs
locally and still uses all completed price searches; missing prices remain allowances.
Road routing is optional; enable only for a trip where you intend to compare driving.
No raw provider diagnostics are displayed in the traveler UI; a missing live result
is presented as a neutral search option with a retry link. Data sources retain
successful snapshots, while technical outcomes remain available in API evidence.
Optional map optimization has a five-second budget; geographic clustering and
on-demand routes remain available. Enable **Add detailed AI personalization** for
extra AI-written activities (up to 16 seconds, in parallel with map optimization).
Server timing budgets are best effort, not guaranteed network or queue times.
Tune `PLAN_LIVE_TIMEOUT_SECONDS`, `PLAN_AI_TIMEOUT_SECONDS` and
`PLAN_MAP_TIMEOUT_SECONDS` in `.env` if needed.
AI personalization (when enabled) enriches the middle days in small JSON batches;
invalid or truncated responses leave the complete fallback day cards intact.
Arrival and departure days stay flexible. Places found through MCP retain their
source, address and map link when available; other activities are suggestions,
not verified availability. Prices and live options remain in the provider tabs.

OSRM is strictly optional. Leave `OSRM_BASE_URL` blank for flight trips. The city road-search tool
can use Google Maps Directions through your configured SerpApi key instead; if neither is
configured, it reports that live road metrics are unavailable and can open external map
directions. The dedicated itinerary geometry tool still requires its own routing server. Missing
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
**Open in Google Maps** opens the selected day, including its hotel/custom start
and mapped stops in order, in a new browser tab or supported Maps mobile app.
Individual attraction and stay links use provider coordinates where available;
unlocated named places use a Google Maps text search. The selected walking,
driving or public transport mode is included. Long routes are split into
mobile-compatible parts, and public transport uses individual legs. No Google
Maps API key is needed for these external links. Google calculates the route
when the traveler opens the link; its live directions are not imported into
the in-app Leaflet map. See [Google Maps URLs](https://developers.google.com/maps/documentation/urls/get-started).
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


### Road route search and HTTP 404

Give `OSRM_BASE_URL` the base address of an authorized OSRM-compatible server, for example
`https://your-router.example/osrm`. A copied `/route/v1/driving` or `/table/v1/driving`
endpoint is normalized so requests do not duplicate the API path. If a provider uses a
different path prefix, retain that prefix. The URL must not include credentials,
unrecognized query parameters, or fragments. A 404 can also mean the server's route
endpoint or reverse proxy is not mounted correctly.

If OSRM is missing or returns an error, the city road-search MCP tool tries the existing
`SERPAPI_API_KEY` with Google Maps Directions (driving mode only). It exposes provider-returned
meters and seconds converted to km and estimated driving duration; other travel modes
and incomplete metrics are rejected. This can consume a SerpApi search credit, so set
`SERPAPI_ROAD_FALLBACK=0` to disable the fallback. The app never silently uses a public OSRM
demo or estimates travel duration from straight-line distance. Itinerary map geometry
and multi-point travel-time matrices still use authorized OSRM/OTP infrastructure.

## Smart budget management

Open **Expenses & budget** after generating a trip. The budget reconciliation node runs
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

The homepage uses native CSS transitions and animations plus a small `home-motion.js` module—no third-party animation CDN. The control-free slideshow starts its first transition after 2 seconds, then transitions every 3 seconds, with a 2-second eased opacity dissolve. Two permanent image layers are used, with the next image decoded before switching and no concurrent zoom animation. It continues rotating even when the hero is hovered, focused, or the OS requests reduced motion; the gentle opacity-only dissolve and photo rotation remain active even under reduced motion. The HTML shell is not cached and the app, motion module and data use a shared content-based asset version, refreshed on server restart. Three additional licensed photographs are described in `web/assets/hero-photos.json`. Search suggestions use the local catalogue while allowing any typed city.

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
- `get_driving_route`: authorized OSRM or configured SerpApi Directions road distance/duration.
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


## Trip Studio: editing, accounts and sharing

Generate a plan and open **Itinerary**. Select a day, drag activities to change their order
or drop them on another day. On touchscreens, use the up/down buttons and the day selector
in the Edit dialog. Add, edit, replace or remove activities, then undo the last change if
needed. The map uses confirmed coordinates from the trip's place results, and manual
changes invalidate the previously optimized route; calculate a new route after editing.
The desktop split view keeps the map beside the timeline; on mobile use Show map.

**My trips** stores local plans and allows side-by-side comparisons of up to three. Create
a separate username/password account there, then open a saved trip and click **Sync account**.
Choose a 3–32 character username using letters, numbers, dots, underscores or hyphens,
or use an email address as an optional login identifier. Registration requires a unique
password of at least 12 characters and confirmation in the form. Email identifiers are
not verified and cannot be used for password recovery. Existing accounts are unchanged.
If registration succeeds but sign-in cannot be verified, enable same-site cookies and
use the same host (e.g. `http://127.0.0.1:8000`) consistently; then select Sign in.
Changes are cached on the device as you edit, and synced only when explicitly requested.
Refresh synced trips on another device after signing in. Concurrent writes use revision
checks; when a conflict occurs, make a local copy or load the newest revision, then resolve
the differences. This is asynchronous collaboration, not simultaneous live co-editing.

After syncing as owner, use **Share** to create a seven-day view-only link or a single-use
editor invitation. Public previews contain destinations, dates and activity titles, not
expense records, private notes or detailed hotel data. Editor invitations require sign-in
and give the recipient access to the complete synced plan (including notes and expenses).
Only the owner can grant or revoke access. Revoking access cannot delete copies that another
person has already downloaded or cached while offline.

**Download PDF** generates a paginated itinerary on-device with a bundled jsPDF library
and Noto Sans font (licenses in `web/assets/vendor/pdf/`). For text outside the bundled
font's supported scripts, use **More → Print / Save PDF**. A service worker caches the
versioned empty app shell and PDF assets after an online first visit. Saved plans,
activity edits and INR spending remain accessible in the same browser while offline.
Live provider searches, maps' external tile imagery, currency rates, sync and sharing
need connectivity. Your browser's cache and local storage may be cleared by the browser
or user; export important trips and sync for backup. Avoid keeping private plans on shared
devices, especially while signed in. Sign out online to remove account-cached trips.
Live weather is a current/near-term forecast rather than a booking guarantee.

### Weather reliability

The Weather MCP tool now queries Open-Meteo using a single 16-day forecast-window parameter
and filters the returned dates locally. It always tries current weather, even if all travel
dates are beyond the available forecast. The interface labels trip-date, partly available,
and near-term outlook separately. If the main provider is unavailable and SerpApi is configured,
a returned Google Weather current-condition result is used only when its temperature unit is
valid; no future conditions are fabricated. Refresh destination weather in Explore & weather
or use the standalone Weather tool.

For a licensed or self-hosted Open-Meteo service, configure
`OPEN_METEO_FORECAST_URL`, `OPEN_METEO_GEOCODING_URL` and
`OPEN_METEO_API_KEY` as appropriate. The default public endpoint is intended for noncommercial
use; consult [Open-Meteo's terms](https://open-meteo.com/en/terms) for production use.

### Deployment requirements and QA

For a portable single-server container setup, see [Deployment guide](docs/DEPLOYMENT.md).
The Docker image serves the existing frontend and API, starts MCP internally, and persists
accounts and saved trips in a named volume. Docker Compose defaults to loopback access; an
authorized administrator must configure public HTTPS ingress before going live.


The account API uses a SQLite database with hashed passwords, expiring hashed session/share
tokens, same-origin JSON writes, request throttles and ownership checks. Deploy one service
instance with a persistent, backed-up volume. Set `VOYAGEGRAPH_DB_PATH` to that volume's
database file, enable HTTPS, and set `VOYAGEGRAPH_SECURE_COOKIE=1`. Keep the database out of Git.
Use ingress request-body and rate limits, trusted proxy settings, monitoring and backups;
validate provider credentials, licensing and connectivity before publishing.
For multi-instance deployments migrate the account store to a shared database and shared
rate limiter. Account recovery, email verification, deletion/export workflows and independent
security/load testing are still required for a public production service.

Run the checks:

```powershell
uv sync --locked --extra dev
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
node --test tests/test_budget_ui.mjs tests/test_trip_editor.mjs tests/test_studio_ui.mjs
```

The browser smoke suite uses isolated fixture providers and a temporary SQLite database,
not real bookings or paid provider calls. In two local terminals run:

```powershell
uv run --locked python -m tools.browser_fixture_server
```

```powershell
uv run --locked --with playwright python -m playwright install chromium
uv run --locked --with playwright python -m tools.browser_smoke
```

The smoke suite checks desktop, tablet and mobile layouts, editing, budget entries, PDF,
account sync, view shares, and offline saved plans. In production, use a separate staging
environment to test live providers and deployment-specific limits.
