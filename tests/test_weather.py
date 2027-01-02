from datetime import date, timedelta

import mcp_server


def test_forecast_window_and_trip_date_selection(monkeypatch):
    today = date.today()
    days = [str(today + timedelta(days=i)) for i in range(16)]

    def request(url, params):
        if "name" in params:
            return {
                "results": [
                    {"name": "Indore", "country": "India", "latitude": 22.72, "longitude": 75.86}
                ]
            }
        assert params["forecast_days"] == 16
        assert "start_date" not in params and "end_date" not in params
        return {
            "current": {"temperature_2m": 21, "time": days[0] + "T12:00"},
            "daily": {"time": days, "temperature_2m_max": [25] * 16},
        }

    monkeypatch.setattr(mcp_server, "_weather_json", request)
    a = mcp_server.weather_data("Indore", days[3], days[5])
    assert a["forecast_scope"] == "trip_dates"
    assert len(a["forecast"]) == 3
    a = mcp_server.weather_data("Indore", days[14], str(today + timedelta(days=20)))
    assert a["forecast_scope"] == "partial_trip_dates"
    assert len(a["forecast"]) == 2
    a = mcp_server.weather_data(
        "Indore", str(today + timedelta(days=40)), str(today + timedelta(days=45))
    )
    assert a["forecast_scope"] == "outside_horizon"
    assert a["current"]["temperature_2m"] == 21
    assert len(a["forecast"]) == 16


def test_provider_failure_is_not_fabricated(monkeypatch):
    monkeypatch.setattr(mcp_server, "_weather_json", lambda *_: {})
    monkeypatch.delenv("SERPAPI_API_KEY", raising=False)
    a = mcp_server.weather_data("Unknown city")
    assert "error" in a and "current" not in a
