# VoyageGraph travel studio upgrade

## Baseline and inspiration

The original project had one LLM-directed LangGraph workflow, six FastMCP tools,
a single planning form, and in-session chat. It already separated API calls from
the UI and bounded LLM usage. The new workspace keeps the CLI and dynamic agent.

GuavaTrips publicly describes preference-driven itineraries, destination discovery,
routing and practical trip checks, and human review before booking. These are
product inspirations, not a claim about its private code, services or APIs.
VoyageGraph uses an original interface and its own independently implemented agents.
References: https://www.guavatrips.com/faq and https://www.guavatrips.com/privacy-policy.

## Routes and data flow

| Workspace view | MCP tools |
| --- | --- |
| Trip studio | Outbound and return flights, stays, weather, discovery, itinerary, budget, places, optional road route |
| Explore | search_local_places, search_destination_guides |
| Flights | search_flights |
| Stays | search_hotels |
| Weather | get_weather_forecast |
| Road routes | get_driving_route |
| Saved trips | session-only evidence and export |
| System | configuration and architecture |

1. The trip brief validates exact dates, cities, party size and budget.
2. The task router creates named agent tasks, reversing the return leg.
3. Each independent LangGraph node calls the shared FastMCP client. The server
   initializes over stdio, executes the tool and stores normalized evidence.
4. The evidence reducer collects status, arguments, results and elapsed time.
   A failed or timed-out provider does not invalidate other completed tasks.
5. The UI renders returned data without fabricated fares or availability.
6. Optional Groq synthesis uses compact evidence from this same run; optional
   conversational refinement uses the original bounded dynamic agent.
7. Export retains provider evidence and refinements. Saving is session-only.

## Provider setup

- SerpApi: flights, hotels, local places. Use a valid key and available quota.
- Tavily: sourced research. Use a valid key and available quota.
- Open-Meteo: current weather and the provider's forecast horizon. A trip beyond
  the returned horizon is explicitly unavailable, rather than inventing weather.
- OSRM: configure an authorized deployment with OSRM_BASE_URL. Distance and
  driving duration are modelled, not real-time traffic. The map shows endpoints,
  not the route geometry. OpenStreetMap attribution is included.
- Groq: optional itinerary writing and chat; not necessary for structured tools.

Do not commit API keys or expose the MCP server publicly; the default transport is
local stdio. See provider terms and quotas before deploying a public service.

## Verification

Run `uv sync --locked --extra dev`, `uv run --locked pytest -q`,
`uv run --locked ruff check .` and `uv run --locked ruff format --check .`.

The tests cover the MCP contract, graph fan-out, simulated failures and timeouts,
provider normalization, Streamlit navigation and partial results. Tests do not
require billed provider calls. Real provider credentials and a suitable network
are needed for a live end-to-end acceptance run.

## Next production milestones

- Multi-city itinerary optimization, geographic clustering and route geometry.
- Durable database with per-user access and consent; revision history.
- Provider-specific retries, cache, global rate limits and concurrency quotas.
- Structured AI itinerary schema with evidence identifiers and plan editing.
- Deployment with authentication, monitoring and integration tests.
- Booking partner integrations and a user-confirmed quote workflow, after
  provider approval. No booking/payment functionality is included in this version.

