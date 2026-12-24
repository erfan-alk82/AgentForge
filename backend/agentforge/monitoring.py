"""Run statistics and live resource usage for the monitoring page.

Statistics are SQL aggregates over the runs and approvals tables. Resource
usage comes from psutil; inside a container, memory and CPU figures can
reflect the host rather than the container's limits.
"""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import psutil

from agentforge.routing_report import report
from agentforge.storage_contract import StorageBackend

ACTIVITY_DAYS = 14
RECENT_FAILURES = 5
CPU_SAMPLE_S = 0.2


@dataclass(frozen=True)
class DiskUsage:
    label: str
    path: str
    total: int
    used: int
    free: int
    percent: float


class MonitoringService:
    def __init__(self, storage: StorageBackend, disk_paths: dict[str, Path]) -> None:
        self._storage = storage
        self._disk_paths = disk_paths
        self._process = psutil.Process(os.getpid())
        self._started = time.time()

    async def summary(self, active_runs: int) -> dict[str, Any]:
        stats = await self._storage.run_statistics(
            since=(datetime.now(UTC) - timedelta(days=ACTIVITY_DAYS - 1)).date().isoformat(),
            failures=RECENT_FAILURES,
        )
        return {**stats, "active_runs": active_runs, "activity": _fill_days(stats["activity"])}

    async def routing(self, *, suggest: bool) -> dict[str, Any]:
        return report(await self._storage.list_routing_records(), suggest=suggest)

    async def resources(self, active_runs: int) -> dict[str, Any]:
        return await asyncio.to_thread(self._sample, active_runs)

    def _sample(self, active_runs: int) -> dict[str, Any]:
        memory = psutil.virtual_memory()
        with self._process.oneshot():
            process = {
                "rss": self._process.memory_info().rss,
                "threads": self._process.num_threads(),
                "cpu_percent": self._process.cpu_percent(interval=None),
                "uptime_s": round(time.time() - self._started),
                "children": len(self._process.children(recursive=True)),
            }
        return {
            "cpu_percent": psutil.cpu_percent(interval=CPU_SAMPLE_S),
            "cpu_count": psutil.cpu_count() or 1,
            "load_avg": list(os.getloadavg()) if hasattr(os, "getloadavg") else None,
            "memory": {"total": memory.total, "used": memory.used, "percent": memory.percent},
            "disks": [d.__dict__ for d in self._disks()],
            "process": process,
            "active_runs": active_runs,
            "sampled_at": datetime.now(UTC).isoformat(),
        }

    def _disks(self) -> list[DiskUsage]:
        disks = []
        for label, path in self._disk_paths.items():
            try:
                usage = psutil.disk_usage(str(path))
            except OSError:
                continue
            disks.append(
                DiskUsage(label, str(path), usage.total, usage.used, usage.free, usage.percent)
            )
        return disks


def _fill_days(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One entry per day (oldest first), zero-filled, so charts have no gaps."""
    by_day = {row["day"]: row for row in rows}
    today = datetime.now(UTC).date()
    days = [today - timedelta(days=offset) for offset in range(ACTIVITY_DAYS - 1, -1, -1)]
    return [
        by_day.get(day.isoformat(), {"day": day.isoformat(), "runs": 0, "failed": 0, "tokens": 0})
        for day in days
    ]
