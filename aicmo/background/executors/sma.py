"""Executor for Social Media Audit tasks (task kind "social_media_audit")."""

from __future__ import annotations

import logging

from aicmo import storage
from aicmo.sma import service
from aicmo.storage import sma as sma_store

logger = logging.getLogger(__name__)


async def run_sma_executor(ctx) -> None:
    payload = ctx.task["payload"]
    audit_id = int(payload["audit_id"])

    async def emit(phase: str, summary: str) -> None:
        await ctx.emit(event_type="progress", phase=phase, status="running", summary=summary)

    try:
        project = await storage.get_project(int(payload["project_id"]))
        if not project:
            raise ValueError("Project not found")
        result = await service.run_audit(
            project, audit_id, int(payload.get("range_days", 30)), force=bool(payload.get("force")), emit=emit,
        )
        overall = result["scores"]["overall"]
        await ctx.complete({"audit_id": audit_id, "overall_score": overall.get("score"),
                            "provisional": overall.get("provisional")})
    except Exception as exc:  # noqa: BLE001 - record any failure on the audit row
        logger.exception("Social media audit %s failed", audit_id)
        await sma_store.update_audit(audit_id, status="failed", error=str(exc)[:500], completed_at="now")
        await ctx.fail({"message": str(exc)[:500], "audit_id": audit_id})
