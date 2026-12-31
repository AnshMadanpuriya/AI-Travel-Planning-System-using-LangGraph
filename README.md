# VoyageGraph MCP — Agentic AI Travel Planner

VoyageGraph is a production-style travel-planning project that combines **LangGraph**, the
**Model Context Protocol (MCP)**, **Groq**, and **Streamlit**. The agent discovers tools from a
local FastMCP server and returns source-backed travel evidence. The trip studio uses independent
LangGraph nodes for structured searches, with optional Groq itinerary writing and conversational refinement.

> Recommended GitHub repository name: `voyagegraph-mcp-travel-planner`

## What makes this project different

- Real MCP client/server integration instead of direct Python tool imports in the agent.
- Dedicated parallel LangGraph agents for structured trips, plus the original bounded conversational workflow.
- Multi-page travel workspace: trip studio, destination discovery, flights, stays, weather, road routes, saved trips, and system status.
- Search snapshots appear as structured cards and maps, with source timestamps and independent failure states.
- Live Google Flights and Google Hotels snapshots through SerpApi.
- Current weather and forecasts through Open-Meteo, with no weather key required.
- Current destination research through Tavily with source URLs.
- Deterministic itinerary and budget tools for transparent calculations.
- An original Streamlit travel workspace with dedicated views, capability configuration and per-agent MCP evidence.
- In-session plan persistence with contextual follow-up questions and complete-plan downloads.
- No PostgreSQL installation required for the default local setup.
- Secrets excluded from Git, plus automated syntax and unit checks in GitHub Actions.

## Architecture

```mermaid
flowchart TD
    UI["Trip studio / search pages"] --> ROUTER["Validated task router"]
    ROUTER --> AGENT["Parallel LangGraph agent nodes"]
    UI --> CHAT["Optional conversational refinement"]
    CHAT --> CLIENT
    CLI["Python CLI"] --> AGENT
    AGENT --> CLIENT["FastMCP client"]
    CLIENT --> SERVER["VoyageGraph MCP server"]
    SERVER --> APIS["Flights · Hotels · Weather · Search"]
    APIS --> SERVER
    SERVER --> CLIENT
    CLIENT --> AGENT
    AGENT --> PLAN["Grounded travel plan"]
```

The UI never calls travel providers directly. `src/travel_planner/workspace.py` validates the brief,
creates an explicit task per agent, and runs a LangGraph fan-out/fan-in workflow through FastMCP.
Structured searches work without Groq; an optional single model call writes an itinerary from
existing evidence. `src/travel_planner/agent.py` retains the original dynamic tool selection
and two-model-request workflow for CLI and conversational refinement.

The Streamlit session retains the generated plan and recent conversation so users can ask
follow-up questions without repeating the full trip brief. It does not write conversation data to
a database. Saved trips are session-only; export JSON for durable copies.

## MCP tools

| Tool | Purpose | Key required |
|---|---|---|
| `search_flights` | Live one-way Google Flights snapshot | SerpApi |
| `search_hotels` | Live Google Hotels snapshot | SerpApi |
| `get_weather_forecast` | Current conditions and up to 16-day forecast | No |
| `search_destination_guides` | Current destination and attraction research | Tavily |
| `create_itinerary` | Realistic day-by-day skeleton | No |
| `calculate_trip_budget` | Transparent INR allocation | No |
| `search_local_places` | Attractions, restaurants, parks and museums with coordinates | SerpApi |
| `get_driving_route` | Road distance and estimated duration | Authorized OSRM endpoint |

## Project structure

```text
.
├── .github/workflows/ci.yml       # automated checks
├── .streamlit/config.toml          # theme and privacy settings
├── .vscode/launch.json            # one-click VS Code run profiles
├── examples/sample_queries.md      # ready-to-run prompts
├── src/travel_planner/
│   ├── agent.py                    # LangGraph + MCP orchestration
│   ├── workspace.py                # structured multi-agent graph
│   └── config.py                   # safe environment configuration
├── tests/                           # offline calculations and MCP contract tests
├── tools/                           # compatibility wrappers
├── frontend.py                     # Streamlit interface
├── main.py                         # CLI entry point
├── mcp_server.py                   # FastMCP tools and API normalization
├── travel_mcp_server.py            # compatibility MCP entry point
├── pyproject.toml
└── requirements.txt
```

## Run in VS Code

### 1. Clone and open the project

```bash
git clone https://github.com/AnshMadanpuriya/AI-Travel-Planning-System-using-LangGraph.git
cd AI-Travel-Planning-System-using-LangGraph
code .
```

### 2. Install uv

Windows PowerShell:

```powershell
winget install --id astral-sh.uv -e
```

Close and reopen the terminal if `uv` is not recognized after installation. Confirm it with:

```powershell
uv --version
```

macOS/Linux and alternative installation methods are documented in the
[official uv installation guide](https://docs.astral.sh/uv/getting-started/installation/).

### 3. Create the locked project environment

```bash
uv sync --locked
```

`uv` reads `.python-version`, creates `.venv`, installs Python 3.13 when necessary, and installs the
exact dependency versions recorded in `uv.lock`. You do not need to activate `.venv` or run pip.

To include test and lint tools while developing:

```bash
uv sync --locked --extra dev
```

Windows users can instead use the included launcher, which performs the sync and starts the app:

```powershell
.\run_windows.cmd
```

### 4. Add API keys

Copy `.env.example` to `.env`, then replace the placeholder values:

```env
GROQ_API_KEY=your_groq_api_key
GROQ_MODEL=openai/gpt-oss-120b
SERPAPI_API_KEY=your_serpapi_key
TAVILY_API_KEY=your_tavily_api_key
```

`GROQ_API_KEY` is required only for AI drafts, chat refinements and CLI. SerpApi enables live flights, hotels and places. Tavily enables current
destination research. Weather works without an API key where network access is available. Set
`OSRM_BASE_URL` to an authorized/self-hosted OSRM server for road searches; no public demo is used by default.
Provider credentials are server-side only.

If an API key has ever been committed to GitHub, revoke it in the provider dashboard and create a
new one. Deleting `.env` in a later commit does not remove the old value from Git history.

### 5. Start the app

```bash
uv run --locked streamlit run frontend.py
```

Open the local URL shown in the terminal, normally `http://localhost:8501`.

Always start VoyageGraph with `uv run` or `.\run_windows.cmd`. If a traceback mentions a global
path such as `Python310\Lib\site-packages`, the app was started with the wrong Python interpreter.

You can also open VS Code's **Run and Debug** panel and choose
**VoyageGraph: Streamlit UI**. The MCP server starts automatically as a local stdio subprocess
when the agent handles a request; you do not need a second terminal.

## Other run modes

Interactive CLI:

```bash
uv run --locked python main.py
```

Single request:

```bash
uv run --locked python main.py "Plan a 5-day trip from Indore to Goa next month for two people"
```

Run the MCP server directly for inspection:

```bash
uv run --locked python mcp_server.py
```

Run checks:

```bash
uv run --locked python -m compileall -q .
uv run --locked pytest -q
uv run --locked ruff format --check .
uv run --locked ruff check .
```

Example requests are available in [`examples/sample_queries.md`](examples/sample_queries.md).

## Reliability and safety

- The structured workspace allows up to 50 seconds for an MCP session, with 25-second per-tool waits. Optional AI writing has a separate 20-second limit. The initial budget split reserves 35% of the target for intercity travel or other costs; this is a planning assumption, not a fare quote.
- For conversational refinement, a 55-second planning budget includes MCP startup; individual model calls are limited to 18 seconds.
  Searches run together for up to 20 seconds, reserving time for the final answer. Slow services can
  produce clearly marked partial results; a complete, verified plan within one minute is not guaranteed.
- Output tokens, recent conversation history, and model-facing search evidence are bounded to suit
  Groq's 8,000-token/minute tier. Original tool results remain available in the MCP activity trace.
  Actual first-call usage informs the final payload size; token estimates are conservative heuristics.
- HTTP 413 triggers one smaller request. HTTP 429 stops promptly with any completed results retained;
  other apps sharing your Groq organization can still exhaust its token allowance.
- Existing `.env` files work with the new defaults. `MAX_AGENT_STEPS` is retired. Optional controls:
  `PLANNER_TIMEOUT_SECONDS=55` (maximum 55), `GROQ_MAX_OUTPUT_TOKENS=1536` (maximum 1536), and
  `GROQ_TPM_BUDGET=8000` (set this to your account's allowance; it does not increase provider limits).
- Flight and hotel data are search-time snapshots, never booking guarantees.
- The system prompt forbids invented fares, schedules, ratings, policies, and availability.
- Tool errors return structured messages so the agent can disclose missing verification.
- User-generated answers are rendered as Markdown, not injected as unsafe HTML.
- `.env`, generated plans, caches, and local environments are ignored by Git.
- Streamlit usage telemetry is disabled in the checked-in configuration.

## Upgrade details

See [architecture and implementation roadmap](docs/WORKSPACE_UPGRADE.md) for workflow, provider setup, testing, and the next production milestones.

## License

MIT — see [LICENSE](LICENSE).
