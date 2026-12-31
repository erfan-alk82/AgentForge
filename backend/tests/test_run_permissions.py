from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from agentforge.config import Settings
from agentforge.identity import ProjectScope, current_scope
from agentforge.models import Permissions, ProjectRecord, utcnow
from agentforge.run_permissions import resolve
from tests.test_continue import Models, _start
from tests.test_resume import _finished, _server


@pytest.mark.anyio
async def test_member_snapshot_is_capped_and_ask_first_still_applies() -> None:
    storage = AsyncMock()
    storage.get_project.return_value = None
    storage.get_setting.return_value = {"files": "off", "commands": "auto", "github": "ask"}
    snapshot = Permissions(files="auto", commands="auto", github="auto")
    token = current_scope.set(ProjectScope("team", "member"))
    try:
        actual = await resolve(storage, snapshot)
        assert actual == Permissions(files="off", commands="auto", github="ask")
        storage.get_setting.assert_awaited_once_with("permissions:team")
        storage.get_project.return_value = ProjectRecord(
            id="team",
            name="Team",
            created_at=utcnow(),
            product_owner_agent_id="lead",
            po_ask_level="ask_first",
        )
        assert await resolve(storage, snapshot) == Permissions(files="off")
    finally:
        current_scope.reset(token)


def test_restart_preserves_task_choices_and_does_not_repeat_steps(
    settings: Settings, tmp_path: Path
) -> None:
    policy = {"files": "auto", "commands": "off", "github": "ask"}
    with _server(settings, Models("quota")) as api:  # type: ignore[arg-type]
        api.put("/api/v1/settings/permissions", json=policy)
        run_id, good = _start(api, tmp_path / "work")
        assert _finished(api, run_id)["paused"]
    models = Models("quota")
    with _server(settings, models) as api:  # type: ignore[arg-type]
        assert api.get("/api/v1/settings/permissions").json() == policy
        api.put("/api/v1/settings/permissions", json=Permissions().model_dump())
        response = api.post(f"/api/v1/runs/{run_id}/resume", json={"provider_id": good})
        assert response.status_code == 200
        done = _finished(api, run_id)
        assert done["permissions"] == policy
        assert models.calls == [("good", "step2"), ("good", "reviewer")]
