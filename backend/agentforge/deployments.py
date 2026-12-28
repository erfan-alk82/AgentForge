"""Deploy after a merge, and roll back (#92, ADR 0047).

Off until a project owner sets a command or a webhook. Each deployment is a record with a
snapshot of what will happen; unless the owner chose automatic deploys, nothing runs before an
owner approves that record. The commands run on this server, as its user, with no sandbox.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import re
import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from agentforge.agent.errors import WorkspaceError
from agentforge.agent.policy import redact
from agentforge.agent.workspace import Workspace
from agentforge.config import Settings
from agentforge.errors import AppError, ConflictError, NotFoundError
from agentforge.identity import DEFAULT_PROJECT_ID
from agentforge.models import AuditEntry, DeployConfig, Deployment, DeploymentKind, utcnow
from agentforge.storage_contract import StorageBackend

logger = logging.getLogger(__name__)

SETTING = "deploy"
TIMEOUT_S = 900.0
WEBHOOK_TIMEOUT_S = 30.0
MAX_OUTPUT_CHARS = 8_000
POLICY = "project policy"
_SHA = re.compile(r"^[0-9a-f]{7,64}$")
_LOOPBACK = ("localhost", "127.0.0.1", "::1")


def setting_key(project_id: str) -> str:
    return SETTING if project_id == DEFAULT_PROJECT_ID else f"{SETTING}:{project_id}"


def check_webhook(url: str) -> str:
    parts = urlsplit(url)
    if not parts.hostname or not (
        parts.scheme == "https" or (parts.scheme == "http" and parts.hostname in _LOOPBACK)
    ):
        raise AppError("invalid_webhook", "A webhook is an https:// address.")
    return url


def _digest(config: DeployConfig, kind: DeploymentKind) -> str:
    """What an approval covers: change the command or webhook and it must be asked again."""
    command = config.deploy_command if kind == "deploy" else config.rollback_command
    return hashlib.sha256(json.dumps([command, config.webhook]).encode()).hexdigest()


class Deployments:
    def __init__(
        self, storage: StorageBackend, http: httpx.AsyncClient, settings: Settings
    ) -> None:
        self._storage = storage
        self._http = http
        self._settings = settings
        self._tasks: set[asyncio.Task[None]] = set()

    async def startup(self) -> None:
        # A deploy cut off by a restart may have half happened: say so, never repeat it.
        await self._storage.fail_running_deployments("AgentForge stopped while this was running.")

    async def shutdown(self) -> None:
        for task in self._tasks:
            task.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    async def idle(self) -> None:
        """Wait for what is running (used by tests)."""
        await asyncio.gather(*self._tasks, return_exceptions=True)

    # -- configuration ------------------------------------------------------

    async def config(self, project_id: str) -> DeployConfig:
        stored = await self._storage.get_setting(setting_key(project_id))
        return DeployConfig.model_validate(stored) if stored else DeployConfig()

    async def configure(self, project_id: str, changes: dict[str, Any]) -> DeployConfig:
        """`webhook` left out keeps the saved one; an empty string removes it."""
        current = await self.config(project_id)
        if changes.get("webhook"):
            check_webhook(changes["webhook"])
        changed = current.model_copy(update={k: v for k, v in changes.items() if v is not None})
        await self._storage.set_setting(setting_key(project_id), changed.model_dump())
        return changed

    # -- records ------------------------------------------------------------

    async def list(self, project_id: str) -> list[Deployment]:
        return await self._storage.list_deployments(project_id)

    async def get(self, project_id: str, deployment_id: str) -> Deployment:
        found = await self._storage.get_deployment(deployment_id)
        if found is None or found.project_id != project_id:
            raise NotFoundError("deployment_not_found", "Deployment not found.")
        return found

    async def on_merged(
        self, project_id: str, *, repo: str, number: int, sha: str, workspace: str
    ) -> Deployment | None:
        """A pull request was merged. Recorded once, however often it is reported."""
        config = await self.config(project_id)
        if not (config.deploy_command or config.webhook) or not _SHA.match(sha):
            return None
        record = self._new(
            config,
            "deploy",
            project_id,
            deployment_id=hashlib.sha256(
                f"{project_id}:{repo}#{number}:{sha}".encode()
            ).hexdigest()[:32],
            repo=repo,
            sha=sha,
            previous=await self._last_deployed(project_id),
            workspace=workspace,
            requested_by=f"merge of {repo}#{number}",
        )
        if not await self._storage.add_deployment(record):
            return None
        if config.auto:
            return await self._start(record, approved_by=POLICY)
        return record

    async def request_rollback(self, project_id: str, user: str) -> Deployment:
        """A pending record that returns to what was deployed before the last deploy."""
        config = await self.config(project_id)
        if not (config.rollback_command or config.webhook):
            raise ConflictError("no_rollback", "Set a rollback command or a webhook first.")
        done = [
            d for d in await self.list(project_id) if d.status == "succeeded" and d.kind == "deploy"
        ]
        if not done:
            raise ConflictError("nothing_deployed", "Nothing was deployed yet.")
        last = done[0]
        record = self._new(
            config,
            "rollback",
            project_id,
            deployment_id=uuid.uuid4().hex,
            repo=last.repo,
            sha=last.previous_sha,
            previous=last.sha,
            workspace=last.workspace,
            requested_by=user,
        )
        await self._storage.add_deployment(record)
        return record

    async def approve(self, project_id: str, deployment_id: str, user: str) -> Deployment:
        record = await self.get(project_id, deployment_id)
        config = await self.config(project_id)
        if record.config_digest != _digest(config, record.kind):
            raise ConflictError(
                "deploy_changed",
                "The command or webhook changed since this was requested. Reject it and start "
                "again.",
            )
        return await self._start(record, approved_by=user)

    async def reject(self, project_id: str, deployment_id: str, user: str) -> Deployment:
        record = await self.get(project_id, deployment_id)
        if record.status != "pending":
            raise ConflictError("deploy_decided", "This was already decided.")
        changed = record.model_copy(
            update={"status": "rejected", "approved_by": user, "updated_at": utcnow()}
        )
        await self._storage.save_deployment(changed)
        return changed

    def _new(
        self,
        config: DeployConfig,
        kind: DeploymentKind,
        project_id: str,
        *,
        deployment_id: str,
        repo: str,
        sha: str,
        previous: str,
        workspace: str,
        requested_by: str,
    ) -> Deployment:
        now = utcnow()
        return Deployment(
            id=deployment_id,
            project_id=project_id,
            kind=kind,
            repo=repo,
            sha=sha,
            previous_sha=previous,
            workspace=workspace,
            command=config.deploy_command if kind == "deploy" else config.rollback_command,
            webhook=bool(config.webhook),
            config_digest=_digest(config, kind),
            requested_by=requested_by,
            created_at=now,
            updated_at=now,
        )

    async def _last_deployed(self, project_id: str) -> str:
        for item in await self.list(project_id):
            if item.status == "succeeded":
                return item.sha
        return ""

    # -- running ------------------------------------------------------------

    async def _start(self, record: Deployment, *, approved_by: str) -> Deployment:
        if not await self._storage.claim_deployment(record.id, approved_by):
            raise ConflictError(
                "deploy_busy", "It was already decided, or another deploy is running."
            )
        running = await self.get(record.project_id, record.id)
        task = asyncio.create_task(self._run(running))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return running

    async def _run(self, record: Deployment) -> None:
        await self._audit(record, "started")
        ok, output = False, "Stopped before it finished."
        try:
            ok, output = await self._execute(record)
        except (WorkspaceError, AppError, OSError) as exc:
            output = str(exc)
        except Exception:  # the record must say it failed, whatever went wrong
            logger.exception("Deployment %s failed", record.id)
            output = "It failed; see the server log."
        finally:
            done = record.model_copy(
                update={
                    "status": "succeeded" if ok else "failed",
                    "output": redact(output)[-MAX_OUTPUT_CHARS:],
                    "updated_at": utcnow(),
                }
            )
            await self._storage.save_deployment(done)
            await self._audit(done, done.status)

    async def _execute(self, record: Deployment) -> tuple[bool, str]:
        config = await self.config(record.project_id)
        if record.config_digest != _digest(config, record.kind):
            return False, "The configuration changed before it could run."
        lines: list[str] = []
        if record.command:
            root = Path(record.workspace)
            if not await asyncio.to_thread(root.is_dir):
                return False, "The workspace folder no longer exists."
            workspace = Workspace(
                root, max_output_chars=MAX_OUTPUT_CHARS, command_timeout_s=TIMEOUT_S
            )
            result = await workspace.run_command(_with_variables(record) + record.command)
            lines.append(result.output)
            if result.timed_out or result.exit_code != 0:
                why = "timed out" if result.timed_out else f"exit code {result.exit_code}"
                return False, "\n".join([*lines, why])
        if config.webhook:
            body = {
                "action": record.kind,
                "repo": record.repo,
                "sha": record.sha,
                "previous_sha": record.previous_sha,
            }
            try:
                response = await self._http.post(
                    config.webhook, json=body, timeout=WEBHOOK_TIMEOUT_S, follow_redirects=False
                )
            except httpx.HTTPError as exc:
                # The address may hold a token, so only the kind of failure is kept.
                return False, "\n".join([*lines, f"Webhook failed ({type(exc).__name__})."])
            lines.append(f"Webhook answered HTTP {response.status_code}.")
            if not 200 <= response.status_code < 300:
                return False, "\n".join(lines)
        return True, "\n".join(lines)

    async def _audit(self, record: Deployment, outcome: str) -> None:
        await self._storage.add_audit(
            AuditEntry(
                at=utcnow(),
                actor_id="",
                actor=record.approved_by,
                project_id=record.project_id,
                method="POST",
                path=f"deployments/{record.id}",
                status=200,
                action=record.kind,
                detail=redact(f"{record.repo} {record.sha}: {record.command}")[:500],
                decision="policy" if record.approved_by == POLICY else "approved",
                approved_by=record.approved_by,
                outcome=outcome,
            )
        )


def _with_variables(record: Deployment) -> str:
    """Set the commit variables for the shell. Only hexadecimal values are ever written."""
    values = {
        "AGENTFORGE_DEPLOY_SHA": record.sha,
        "AGENTFORGE_PREVIOUS_SHA": record.previous_sha,
    }
    safe = {k: v if _SHA.match(v) else "" for k, v in values.items()}
    if sys.platform == "win32":
        return "".join(f"$env:{k}='{v}'; " for k, v in safe.items())
    return "".join(f"export {k}='{v}'; " for k, v in safe.items())
