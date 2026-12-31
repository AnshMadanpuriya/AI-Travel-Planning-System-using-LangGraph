"""Application configuration loaded from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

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
