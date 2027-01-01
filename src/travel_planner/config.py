"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv
from fastmcp.client.transports import PythonStdioTransport

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")


def _configured_secret(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    if not value or value.startswith("your_"):
        return None
    return value


def _positive_int(name: str, default: int) -> int:
    try:
        value = int(os.getenv(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


@dataclass(frozen=True)
class Settings:
    """Runtime settings without ever exposing secret values."""

    groq_api_key: str | None
    groq_model: str
    serpapi_api_key: str | None
    tavily_api_key: str | None
    request_timeout_seconds: int
    mcp_server_path: Path
    planner_timeout_seconds: int = 55
    groq_max_output_tokens: int = 1536
    groq_tpm_budget: int = 8000
    plan_live_timeout_seconds: int = 70
    plan_ai_timeout_seconds: int = 16
    plan_map_timeout_seconds: int = 5

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            groq_api_key=_configured_secret("GROQ_API_KEY"),
            groq_model=os.getenv("GROQ_MODEL", "openai/gpt-oss-120b"),
            serpapi_api_key=_configured_secret("SERPAPI_API_KEY"),
            tavily_api_key=_configured_secret("TAVILY_API_KEY"),
            request_timeout_seconds=_positive_int("REQUEST_TIMEOUT_SECONDS", 30),
            mcp_server_path=PROJECT_ROOT / "mcp_server.py",
            planner_timeout_seconds=min(_positive_int("PLANNER_TIMEOUT_SECONDS", 55), 55),
            groq_max_output_tokens=min(_positive_int("GROQ_MAX_OUTPUT_TOKENS", 1536), 1536),
            groq_tpm_budget=_positive_int("GROQ_TPM_BUDGET", 8000),
            plan_live_timeout_seconds=min(
                max(_positive_int("PLAN_LIVE_TIMEOUT_SECONDS", 70), 65), 90
            ),
            plan_ai_timeout_seconds=min(_positive_int("PLAN_AI_TIMEOUT_SECONDS", 16), 42),
            plan_map_timeout_seconds=min(_positive_int("PLAN_MAP_TIMEOUT_SECONDS", 5), 12),
        )

    def require_agent_key(self) -> None:
        if not self.groq_api_key:
            raise RuntimeError(
                "GROQ_API_KEY is missing. Copy .env.example to .env and add your key."
            )

    def capability_status(self) -> dict[str, bool]:
        return {
            "AI planner": bool(self.groq_api_key),
            "Live flights & hotels": bool(self.serpapi_api_key),
            "Destination research": bool(self.tavily_api_key),
            "Weather forecast": True,
        }


def provider_transport(
    settings: Settings, *, request_timeout_seconds: int | None = None
) -> PythonStdioTransport:
    """Pass only provider configuration and the host's existing network settings.

    MCP stdio deliberately limits inherited environment variables. Deployed
    secrets and authorized HTTPS proxy / CA settings must reach the provider
    subprocess, without passing unrelated credentials into it.
    """
    provider_keys = {
        "SERPAPI_API_KEY",
        "SERPAPI_ROAD_FALLBACK",
        "TAVILY_API_KEY",
        "OSRM_BASE_URL",
        "OSRM_WALK_BASE_URL",
        "OTP_GRAPHQL_URL",
        "OTP_BEARER_TOKEN",
        "REQUEST_TIMEOUT_SECONDS",
        "OPEN_METEO_API_KEY",
        "OPEN_METEO_FORECAST_URL",
        "OPEN_METEO_GEOCODING_URL",
    }
    network_keys = {
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "ALL_PROXY",
        "NO_PROXY",
        "REQUESTS_CA_BUNDLE",
        "CURL_CA_BUNDLE",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
    }
    allowed = provider_keys | network_keys | {key.lower() for key in network_keys}
    env = {key: os.environ[key] for key in allowed if key in os.environ}
    if request_timeout_seconds is not None:
        env["REQUEST_TIMEOUT_SECONDS"] = str(
            min(settings.request_timeout_seconds, request_timeout_seconds)
        )
    return PythonStdioTransport(
        settings.mcp_server_path, env=env, cwd=str(PROJECT_ROOT), keep_alive=False
    )
