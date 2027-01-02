# VoyageGraph single-server deployment

The application can run in one Linux container on an authorized VM (amd64 or
arm64), including FastAPI, the custom frontend, LangGraph and the existing
FastMCP stdio subprocess. No separate public MCP service is required.

This configuration does not create a cloud account or cloud instance, purchase
resources, assign a public address, or guarantee uptime. Provider quotas,
connectivity, service terms and hosting capacity are independent of this image.

## 1. Local/staging container check

Requirements: Docker Engine with Compose v2 on an authorized Linux host, or
Docker Desktop for local development. Work from the repository root.

Copy `.env.example` to `.env` if it does not exist. Keep your existing
`.env` if it already contains configuration. Only a permitted administrator
should configure valid provider credentials. Never commit or send secrets in
chat. No credentials are needed for the offline smoke check.

```bash
docker compose config --quiet
docker compose up -d --build --wait
docker compose exec -T app python -m tools.deployment_smoke
```

Local entrypoint: `http://127.0.0.1:8000/`. To change the host-side local port,
set `VOYAGEGRAPH_PORT` in `.env`. The container's internal port remains 8000.

- `/api/health` reports which provider configuration is present, not actual
  provider connectivity.
- `/api/ready` returns 200 if the app can open and query its local account
  database; it returns a generic 503 when the store is unavailable.
- The smoke command independently exercises the real MCP child process and a
  deterministic budget tool without contacting commercial or external APIs.
- The container logs are visible with `docker compose logs --tail=100 app`.

The app runs as user 10001, with no Linux capabilities, a read-only root
filesystem and a writable temporary filesystem and database volume. The
restart policy restarts stopped containers after crashes or host restart
when Docker itself is running; a health check alone does not restart an
unhealthy process.

## 2. Public access on an administrator-managed server

The Compose port is deliberately bound to loopback. A **public URL is not
created** by starting Compose. Before exposing it, an authorized administrator
must configure a trusted HTTPS reverse proxy, hostname/DNS and certificate,
firewall rules, access and request rate limits, and monitoring. Do not expose
the internal Docker port or the MCP subprocess directly.

For HTTPS, set `VOYAGEGRAPH_SECURE_COOKIE=1` in the deployment environment.
Forward the real Host header, HTTPS scheme and client IP only from trusted
proxy addresses. Configure `FORWARDED_ALLOW_IPS` to the actual trusted
proxy IP or CIDR as seen by the app; never use a wildcard. The loopback
default is deliberately conservative (a host proxy using a Docker bridge
may need a specific trusted bridge address).

Use a reverse-proxy timeout long enough for a complete itinerary request
(allow for live search, itinerary generation and map phases); bound request
size and concurrent requests. An administrator should test HTTPS cookie
behavior, login/logout, saved trips, public sharing, rate limits and actual
provider connectivity on staging before publishing. Ensure a public
deployment has the required provider licenses.

## 3. Persisting trip/account data

The named `trip-data` volume holds `/data/studio.sqlite3` and its WAL files.
Normal container rebuilds and restarts leave the volume in place. Do not
remove the volume or use `docker compose down --volumes` on a host containing
real user data. Use SQLite's online backup API or an administrator-managed
consistent backup, encrypt and restrict the backup, and test restoration.

The current account database is SQLite; one application instance is
intentional. Database migration, email verification/recovery, security/load
testing and suitable provider contracts remain requirements for a larger
production deployment.

CI uses a disposable database, a real MCP child process and an isolated
fixture account to verify login survives a container restart. Never run the
fixture-account arguments against a real account database.
