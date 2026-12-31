from __future__ import annotations

from streamlit.testing.v1 import AppTest


def test_workspace_navigation():
    app = AppTest.from_file("../frontend.py").run(timeout=20)
    assert not app.exception
    for page in ("Explore", "Flights", "Stays", "Weather", "Road routes", "Saved trips", "System"):
        app.sidebar.radio[0].set_value(page).run(timeout=20)
        assert not app.exception, page


def test_structured_trip_partial_results(monkeypatch):
    from travel_planner import workspace

    def fake_fetch(tasks):
        return [
            {
                "agent": task.agent,
                "tool": task.tool,
                "arguments": task.arguments,
                "status": "error",
                "result": {"error": "Mock provider unavailable"},
                "elapsed_seconds": 0.01,
            }
            for task in tasks
        ]

    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setattr(workspace, "fetch_evidence_sync", fake_fetch)
    app = AppTest.from_file("../frontend.py").run(timeout=20)
    app.button[0].click().run(timeout=20)
    assert not app.exception
    assert app.session_state.active_trip is not None
    assert len(app.session_state.active_trip["evidence"]) == 8
    assert any("Some sources" in warning.value for warning in app.warning)
