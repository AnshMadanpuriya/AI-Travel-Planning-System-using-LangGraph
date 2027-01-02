# VoyageGraph native web architecture

## Product reference

GuavaTrips publicly describes preference-driven itineraries, destination
discovery, routes and practical trip checks. These are product inspirations,
not a claim about its private implementation. The VoyageGraph interface and
code are original. References: https://www.guavatrips.com/faq and
https://www.guavatrips.com/privacy-policy.

## Custom frontend

The native HTML/CSS/JavaScript application replaces the previous Streamlit
interface entirely. FastAPI serves the same-origin site and JSON endpoints.
Each main page has a direct URL and survives a browser refresh. The destination
catalog contains five locally hosted, credited real photographs. Responsive
navigation, destination filters, editable planning forms, result tabs, local
saved trips and JSON export are implemented.

## Request flow

1. The browser validates and sends structured fields to POST /api/plan or
   POST /api/search/{kind}; the FastAPI server validates them again.
2. The task router creates only allowed MCP tools. The full trip reverses the
   return flight leg and optionally includes road routing.
3. Each independent LangGraph node calls FastMCP over local stdio. The server
   normalizes travel provider results, with limits and timestamps.
4. The evidence reducer collects status, arguments, results and elapsed time.
   A failed provider does not invalidate completed tasks.
5. Optional Groq synthesis writes a draft using already collected evidence.
   POST /api/refine uses the original bounded dynamic agent.
6. The UI renders normalized evidence, source links, warnings and map links.
   It never claims pricing, availability or a provider connection succeeded
   unless the returned data supports the claim.

## API endpoints

- GET /api/health: configuration status, no secret values or network probes.
- POST /api/plan: validated complete trip brief and optional AI draft.
- POST /api/search/{kind}: flights, stays, experiences, weather or routes.
- POST /api/refine: free-form question against a provided brief.
- GET /docs: FastAPI interactive API schema.

## Verification and boundaries

The automated tests use fake provider responses and real local MCP transport.
They cover router validation, reversed return flights, timeouts, partial data,
allowed tool routing, native page and photo assets, key redaction and bad input.
A browser test runs homepage filters, destination links, trip result tabs,
save/open behavior and responsive navigation using a mocked planning response.

Provider credentials, quotas and network access are required for live acceptance
testing. No external booking, payment, verified hotel inventory or live traffic
is implemented. Saved trips remain local to the browser; export for persistence
beyond that browser. The UI supplies links to geographic coordinates; full map
geometry and optimization are next steps.

Before a public deployment, add authentication, persistent per-user storage,
provider-specific caching, rate limits, request limits and monitoring. The
local process currently uses a simple concurrency semaphore and no public
deployment is configured.

## Future milestones

- Multi-city itinerary optimization, geographic clustering and route geometry.
- Durable database, access control, consent, trip revision history.
- Structured AI itinerary schema with evidence IDs and rich plan editing.
- Provider-specific retries / caching, deployment, observability.


## Smart budget reconciliation

The budget node is now a downstream LangGraph node. It waits for all parallel
searches, passes only relevant normalized flight and hotel evidence to
`build_smart_trip_budget` through MCP, and returns a versioned budget snapshot.
Uncertain group tickets and nightly-rate extrapolations are explicitly estimates;
unavailable provider prices remain editable allowances. All INR arithmetic is
integer paise. The budget workspace compares planned, actual and projected costs
and protects a configurable emergency reserve. User changes and reference-rate
expense snapshots remain browser-local with the existing saved trip format.
`POST /api/budget/convert` accesses the `get_exchange_rate` MCP tool for foreign
currencies; identity conversions need no external request. Effective dates and
retrieval timestamps are retained, and errors do not create fabricated rates.
