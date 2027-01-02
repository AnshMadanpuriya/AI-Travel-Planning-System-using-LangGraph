from __future__ import annotations

import asyncio
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from fastmcp import Client

import mcp_server
import web_app
from travel_planner.budget import build_smart_budget
from travel_planner.workspace import Task, run_tasks

TODAY = date.today().isoformat()


def snapshot(agent, rows, *, travelers=1, currency="INR", status="success"):
    tool = "search_hotels" if agent == "Stays" else "search_flights"
    return {
        "agent": agent,
        "tool": tool,
        "status": status,
        "result": {
            "source": "Fixture search",
            "data_type": "live_search_snapshot",
            "checked_at_utc": TODAY + "T09:00:00+00:00",
            "adults": travelers,
            "currency": currency,
            ("hotels" if agent == "Stays" else "offers"): rows,
        },
    }


def test_budget_uses_search_snapshot_and_preserves_reserve():
    evidence = [
        snapshot("Outbound", [{"airlines": ["Example A"], "price_inr": 15_000}]),
        snapshot("Return", [{"airlines": ["Example B"], "price_inr": 13_000}]),
        snapshot(
            "Stays",
            [{"name": "Example stay", "total_rate_value": 20_000, "nightly_rate_value": 4000}],
        ),
    ]
    result = build_smart_budget(80_000, 10, 5, 1, evidence)
    assert result["target_paise"] == 8_000_000
    assert result["reserve_paise"] == 800_000
    assert result["planned_paise"]["flights"] == 2_800_000
    assert result["planned_paise"]["hotels"] == 2_000_000  # Do not multiply a total by nights.
    assert result["planned_total_paise"] == sum(result["planned_paise"].values())
    assert result["remaining_paise"] == result["spendable_paise"] - result["planned_total_paise"]
    assert result["missing_searches"] == []
    assert result["groups"][0]["options"][0]["kind"] == "search_price"


def test_unknown_group_fare_and_nightly_price_are_estimates():
    evidence = [
        snapshot("Outbound", [{"price_inr": 7000}], travelers=2),
        snapshot("Return", [{"price_inr": 15000, "price_scope": "party"}], travelers=2),
        snapshot("Stays", [{"name": "Example", "nightly_rate_value": 3200}], travelers=2),
    ]
    result = build_smart_budget(80_000, 0, 5, 2, evidence)
    out, ret, stay = [group["options"][0] for group in result["groups"]]
    assert out["quote_paise"] == 700_000 and out["amount_paise"] == 1_400_000
    assert out["kind"] == "search_estimate"
    assert ret["amount_paise"] == 1_500_000 and ret["kind"] == "search_price"
    assert stay["quote_paise"] == 320_000 and stay["amount_paise"] == 1_280_000
    assert stay["kind"] == "search_estimate"


@pytest.mark.parametrize("bad", [None, 0, -5, "NaN", "Infinity", True, "₹500", 0.0001])
def test_invalid_search_prices_use_allowance(bad):
    result = build_smart_budget(80_000, 10, 5, 1, [snapshot("Outbound", [{"price_inr": bad}])])
    assert result["groups"][0]["options"] == []
    assert (
        result["planned_paise"]["flights"]
        == result["allowances_paise"]["outbound"] + result["allowances_paise"]["return"]
    )


def test_partial_or_foreign_or_wrong_party_evidence_is_not_a_quote():
    evidence = [
        snapshot("Outbound", [{"price_inr": 4000}], currency="USD"),
        snapshot("Return", [{"price_inr": 4000}], travelers=3),
        snapshot("Stays", [{"total_rate_value": 5000}], status="error"),
    ]
    result = build_smart_budget(80_001, 15, 4, 2, evidence)
    assert result["missing_searches"] == ["outbound", "return", "stays"]
    assert sum(result["allowances_paise"].values()) == result["spendable_paise"]
    assert result["remaining_paise"] == 0


def test_budget_agent_waits_for_search_evidence_across_real_mcp():
    async def scenario():
        async with Client(mcp_server.mcp) as real_client:

            class StubSearchClient:
                async def call_tool(self, name, args):
                    if name == "search_flights":
                        await asyncio.sleep(0.01)
                        agent = "Outbound" if args["origin"] == "Indore" else "Return"
                        return SimpleNamespace(
                            data=snapshot(agent, [{"price_inr": 9000}])["result"], is_error=False
                        )
                    assert name == "build_smart_trip_budget"
                    assert len(args["evidence"]) == 2
                    return await real_client.call_tool(name, args)

            return await run_tasks(
                [
                    Task("Outbound", "search_flights", {"origin": "Indore"}),
                    Task("Return", "search_flights", {"origin": "Goa"}),
                    Task(
                        "Budget",
                        "build_smart_trip_budget",
                        {"budget_inr": 80_000, "reserve_percent": 10, "days": 5, "travelers": 1},
                    ),
                ],
                StubSearchClient(),
            )

    results = asyncio.run(scenario())
    budget = next(item for item in results if item["agent"] == "Budget")
    assert budget["status"] == "success"
    assert budget["result"]["planned_paise"]["flights"] == 1_800_000
    assert "evidence" not in budget["arguments"]


def test_fx_published_rate_and_timestamp(monkeypatch):
    def provider(url, params):
        assert url.endswith("/USD/INR")
        assert params == {"date": TODAY}
        return {"date": TODAY, "base": "USD", "quote": "INR", "rate": 83.25}

    monkeypatch.setattr(mcp_server, "_get_json", provider)
    data = mcp_server.exchange_rate_data("USD", "INR", TODAY)
    assert data["rate"] == "83.25"
    assert data["rate_date"] == TODAY
    assert data["checked_at_utc"]
    assert data["source"] == "Frankfurter reference rates"


def test_latest_fx_lookup_is_bounded_to_today(monkeypatch):
    def provider(url, params):
        assert params == {"date": TODAY}
        return {"date": TODAY, "base": "USD", "quote": "INR", "rate": "83.25"}

    monkeypatch.setattr(mcp_server, "_get_json", provider)
    assert mcp_server.exchange_rate_data("USD", "INR")["rate_date"] == TODAY


def test_fx_does_not_invent_missing_or_future_rate(monkeypatch):
    monkeypatch.setattr(
        mcp_server,
        "_get_json",
        lambda *args, **kwargs: {"date": TODAY, "base": "USD", "quote": "INR", "rate": -2},
    )
    assert "error" in mcp_server.exchange_rate_data("USD", "INR")
    assert "error" in mcp_server.exchange_rate_data(
        "USD", "INR", str(date.today() + timedelta(days=1))
    )


def test_currency_api_uses_decimal_and_mcp(monkeypatch):
    async def mock(tasks):
        assert tasks[0].tool == "get_exchange_rate"
        return [
            {
                "status": "success",
                "result": {
                    "base": "USD",
                    "quote": "INR",
                    "rate": "83.255",
                    "source": "Fixture",
                    "rate_date": TODAY,
                    "checked_at_utc": TODAY + "T09:00:00Z",
                },
            }
        ]

    monkeypatch.setattr(web_app, "fetch_evidence", mock)
    client = TestClient(web_app.app)
    response = client.post(
        "/api/budget/convert",
        json={"amount": "10.25", "base": "USD", "quote": "INR", "rate_date": TODAY},
    )
    assert response.status_code == 200
    assert response.json()["converted_paise"] == 85336
    assert response.json()["converted_amount"] == "853.36"
    identity = client.post(
        "/api/budget/convert", json={"amount": "123.45", "base": "INR", "quote": "INR"}
    )
    assert identity.json()["converted_paise"] == 12345
    assert (
        client.post(
            "/api/budget/convert", json={"amount": "-5", "base": "USD", "quote": "INR"}
        ).status_code
        == 422
    )


def test_currency_api_fails_without_a_rate(monkeypatch):
    async def unavailable(tasks):
        return [{"status": "error", "result": {"error": "Unavailable"}}]

    monkeypatch.setattr(web_app, "fetch_evidence", unavailable)
    response = TestClient(web_app.app).post(
        "/api/budget/convert", json={"amount": "1", "base": "USD", "quote": "INR"}
    )
    assert response.status_code == 503


def test_mcp_transport_preserves_only_provider_and_network_configuration(monkeypatch):
    from travel_planner.config import Settings, provider_transport

    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.example.test:8080")
    monkeypatch.setenv("SERPAPI_API_KEY", "provider-test-secret")
    monkeypatch.setenv("GROQ_API_KEY", "llm-test-secret")
    monkeypatch.setenv("UNRELATED_SECRET", "should-not-pass")
    transport = provider_transport(Settings.from_env())
    assert transport.env["HTTPS_PROXY"] == "http://proxy.example.test:8080"
    assert transport.env["SERPAPI_API_KEY"] == "provider-test-secret"
    assert "GROQ_API_KEY" not in transport.env
    assert "UNRELATED_SECRET" not in transport.env
    assert not transport.keep_alive
