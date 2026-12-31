"""A task waits, instead of only failing, when a person or time can fix it (ADR 0051)."""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path

import pytest

from agentforge.config import Settings
from agentforge.models import utcnow
from agentforge.pausing import PausePolicy, next_attempt, pause_for
from tests.test_continue import Models, _start
from tests.test_resume import _finished, _server, _until


@pytest.mark.parametrize(
    ("fault", "reason"),
    [("quota", "provider_quota"), ("key", "provider_auth"), ("steps", "step_limit")],
)
def test_a_fixable_cause_pauses_and_survives_a_restart(
    settings: Settings, tmp_path: Path, fault: str, reason: str
) -> None:
    with _server(settings, Models(fault)) as api:  # type: ignore[arg-type]
        run_id, _ = _start(api, tmp_path / "work")
        run = _finished(api, run_id)
        assert (run["status"], run["paused"]["reason"]) == ("failed", reason)
    with _server(settings, Models(fault)) as api:  # type: ignore[arg-type]
        url = f"/api/v1/runs/{run_id}"
        detail = api.get(url).json()
        assert detail["paused"]["reason"] == reason
        listed = next(r for r in api.get("/api/v1/runs").json() if r["id"] == run_id)
        assert detail["resumable"] and listed["resumable"]
        assert api.get(f"{url}/continuation").json()["can_continue"]
        stopped = api.post(f"/api/v1/runs/{run_id}/cancel").json()
        assert (stopped["status"], stopped["paused"]) == ("cancelled", None)
        assert stopped["resumable"] == api.get(url).json()["resumable"] is True


def test_pausing_can_be_turned_off(settings: Settings, tmp_path: Path) -> None:
    with _server(settings, Models("quota")) as api:  # type: ignore[arg-type]
        api.put("/api/v1/settings/pause", json={"enabled": False})
        run_id, _ = _start(api, tmp_path / "work")
        assert _finished(api, run_id)["paused"] is None


def test_a_person_pauses_between_steps(settings: Settings, tmp_path: Path) -> None:
    models = Models("steps")
    with _server(settings, models) as api:  # type: ignore[arg-type]
        run_id, _ = _start(api, tmp_path / "work")
        _until(lambda: ("bad", "step2") in models.calls)
        assert api.post(f"/api/v1/runs/{run_id}/pause").status_code == 200
        assert _finished(api, run_id)["paused"]["reason"] == "paused_by_person"
        assert api.post(f"/api/v1/runs/{run_id}/pause").status_code == 409


@pytest.mark.parametrize(("fault", "attempts"), [("quota", 2), ("key", 0)])
def test_automatic_continuation_stops_at_its_limit(
    settings: Settings, tmp_path: Path, fault: str, attempts: int
) -> None:
    models = Models(fault)
    with _server(settings, models) as api:  # type: ignore[arg-type]
        api.put("/api/v1/settings/pause", json={"auto_continue": True, "max_attempts": 2})
        run_id, _ = _start(api, tmp_path / "work")
        _finished(api, run_id)
        continuer = api.app.state.continuer  # type: ignore[attr-defined]
        preview = api.get(f"/api/v1/runs/{run_id}/continuation").json()
        assert bool(preview["next_retry_at"]) == (fault == "quota")
        later = utcnow() + timedelta(hours=2)
        for _ in range(5):
            api.portal.call(continuer.tick, later)  # type: ignore[union-attr]
            _finished(api, run_id)
        events = api.get(f"/api/v1/runs/{run_id}/events.json").json()
        automatic = [e for e in events if e["type"] == "run.resumed" and e["data"].get("auto")]
        # A wrong key needs a person; a quota is tried the allowed number of times.
        assert len(automatic) == attempts
        assert api.get(f"/api/v1/runs/{run_id}/continuation").json()["next_retry_at"] is None


def test_nothing_continues_by_itself_unless_the_project_says_so(
    settings: Settings, tmp_path: Path
) -> None:
    models = Models("quota")
    with _server(settings, models) as api:  # type: ignore[arg-type]
        run_id, _ = _start(api, tmp_path / "work")
        _finished(api, run_id)
        calls = len(models.calls)
        api.portal.call(api.app.state.continuer.tick, utcnow() + timedelta(days=2))  # type: ignore
        assert len(models.calls) == calls


@pytest.mark.parametrize(
    ("code", "retryable", "pauses"),
    [
        ("budget_exceeded", False, True),
        ("provider_unreachable", True, True),
        ("provider_billing", False, True),
        ("provider_http_error", True, True),
        ("provider_http_error", False, False),
        ("provider_bad_response", False, False),
        ("check_failed", False, False),
        ("internal", False, False),
    ],
)
def test_only_causes_a_person_or_time_can_fix_pause(
    code: str, retryable: bool, pauses: bool
) -> None:
    assert (pause_for(code, retryable, None) is not None) is pauses


@pytest.mark.parametrize("reason", ["budget_exceeded", "step_limit", "paused_by_person"])
def test_these_never_continue_by_themselves(reason: str) -> None:
    rules = PausePolicy(auto_continue=True)
    pause = {"reason": reason, "at": utcnow().isoformat(), "until": None}
    assert not next_attempt(pause, [], rules, utcnow() + timedelta(days=1))
