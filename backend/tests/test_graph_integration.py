"""End-to-end run of the incident workflow against the real database, with a scripted
LLM in place of Groq/Ollama. Checks the wiring: interrupts, checkpointing, revision loop,
parts reservation/consumption, report indexing.

Needs the Docker database: run with FM_INTEGRATION=1 inside the backend container.
"""

import asyncio
import json
import os
from datetime import datetime, timedelta, timezone

import pytest
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatResult

pytestmark = pytest.mark.skipif(os.getenv("FM_INTEGRATION") != "1", reason="needs the Docker database")

MACHINE = "pump-1"


class ScriptedAgentModel(BaseChatModel):
    """Plays each agent's part: one tool call, then a valid submission."""

    @property
    def _llm_type(self) -> str:
        return "scripted-agents"

    def bind_tools(self, tools, tool_choice=None, **kwargs):
        return self

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        system = messages[0].content
        used_tool = any(isinstance(m, ToolMessage) for m in messages)
        revision = "revision 2" in messages[1].content
        if system.startswith("You are the Diagnosis agent"):
            msg = AIMessage("", tool_calls=[
                {"name": "submit_diagnosis", "id": "d2", "type": "tool_call", "args": {
                    "fault_type": "bearing_wear", "confidence": 0.8, "summary": "Drive-end bearing wear.",
                    "root_cause": "Lubricant breakdown", "evidence": ["vibration rising with spikes"],
                    "urgency": "plan_repair", "sources": ["FM-CP200 manual"]}}
            ] if used_tool else [
                {"name": "search_knowledge", "id": "d1", "type": "tool_call",
                 "args": {"query": "vibration rising with impact spikes", "machine_type": "pump"}}
            ])
        elif system.startswith("You are the Maintenance Planner"):
            tech = 3 if revision else 1
            msg = AIMessage("", tool_calls=[
                {"name": "submit_work_order", "id": "p2", "type": "tool_call", "args": {
                    "title": "Replace drive-end bearings", "priority": "high", "stop_machine": False,
                    "steps": ["Apply LOTO", "Replace bearings FM-B-6309 and FM-B-6307"],
                    "parts": [{"part_number": "FM-B-6309", "quantity": 1}], "technician_id": tech,
                    "estimated_hours": 3, "safety_notes": "LOTO", "rationale": "Per manual"}}
            ] if used_tool else [
                {"name": "check_parts", "id": "p1", "type": "tool_call", "args": {"part_numbers": ["FM-B-6309"]}}
            ])
        else:
            msg = AIMessage("## Summary\n- Bearing replaced\n## What was observed\nVibration.\n"
                            "## Diagnosis\nBearing wear.\n## Actions taken\nReplaced.\n## Lessons learned\nGrease.")
        return ChatResult(generations=[ChatGeneration(message=msg)])


async def wait_status(pool, incident_id, wanted, timeout=60):
    for _ in range(timeout * 4):
        status, error = await pool.fetchrow("SELECT status, error FROM incidents WHERE id = $1", incident_id)
        if status == wanted:
            return
        if status == "failed":
            raise AssertionError(f"incident failed: {error}")
        await asyncio.sleep(0.25)
    raise AssertionError(f"timed out waiting for {wanted}, still {status}")


async def scenario(monkeypatch):
    from app import db
    from app.agents import graph as graph_module
    from app.agents import service as service_module
    from app.agents.service import IncidentService
    from app.anomaly.monitor import Monitor
    from app.ingest import Ingestor
    from app.knowledge.store import KnowledgeBase

    monkeypatch.setattr(graph_module, "get_llm", lambda temperature=0.0: ScriptedAgentModel())
    monkeypatch.setattr(service_module, "describe", lambda: {"provider": "test", "model": "scripted", "configured": True})

    pool = await db.connect()
    ing = Ingestor(pool)
    await ing.load_machines()
    kb = KnowledgeBase(pool)
    await kb.sync_folder()
    svc = IncidentService(pool, kb, Monitor(pool, ing.machines), ing.machines)
    await svc.setup()
    stock_before = await pool.fetchval("SELECT quantity FROM parts_inventory WHERE part_number = 'FM-B-6309'")
    incident_id = None
    try:
        inc = await svc.start(MACHINE)
        incident_id = inc["id"]
        await wait_status(pool, incident_id, "awaiting_approval")

        # Supervisor asks for a change -> Planner runs again -> revision 2 replaces revision 1
        await svc.decide(incident_id, "revise", "Assign Sameer instead", "test")
        await asyncio.sleep(0.5)
        await wait_status(pool, incident_id, "awaiting_approval")
        wos = await pool.fetch("SELECT revision, status, technician_id FROM work_orders "
                               "WHERE incident_id = $1 ORDER BY revision", incident_id)
        assert [(w["revision"], w["status"]) for w in wos] == [(1, "superseded"), (2, "pending_approval")]
        assert wos[1]["technician_id"] == 3

        await svc.decide(incident_id, "approve", "", "test")
        await wait_status(pool, incident_id, "approved")
        reserved = await pool.fetchval("SELECT reserved FROM parts_inventory WHERE part_number = 'FM-B-6309'")
        assert reserved >= 1

        await svc.complete(incident_id, "Bearings replaced, vibration normal", "test")
        await wait_status(pool, incident_id, "completed")

        row = await pool.fetchrow("SELECT report, diagnosis FROM incidents WHERE id = $1", incident_id)
        assert row["report"].startswith("## Summary")
        assert json.loads(row["diagnosis"])["fault_type"] == "bearing_wear"
        assert await pool.fetchval("SELECT quantity FROM parts_inventory WHERE part_number = 'FM-B-6309'") \
            == stock_before - 1
        assert await pool.fetchval("SELECT source FROM documents WHERE slug = $1",
                                   f"agent-incident-{incident_id}") == "agent"
        kinds = [r["kind"] for r in await pool.fetch(
            "SELECT kind FROM agent_steps WHERE incident_id = $1 ORDER BY id", incident_id)]
        assert {"tool_call", "tool_result", "output", "decision"} <= set(kinds)

        # Regression: right after the repair the old anomaly lingers for ~20 s. Its next update
        # must not auto-start a duplicate incident.
        lingering = {"id": 0, "machine_id": MACHINE, "severity": "critical",
                     "started_at": (datetime.now(timezone.utc) - timedelta(minutes=2)).isoformat()}
        await svc.on_anomaly("updated", lingering)
        assert await pool.fetchval("SELECT count(*) FROM incidents WHERE machine_id = $1 AND id > $2",
                                   MACHINE, incident_id) == 0
    finally:
        if incident_id is not None:  # leave the demo database as it was
            await pool.execute("UPDATE parts_inventory SET quantity = $1, reserved = 0 "
                               "WHERE part_number = 'FM-B-6309'", stock_before)
            await pool.execute("DELETE FROM documents WHERE slug = $1", f"agent-incident-{incident_id}")
            await pool.execute("DELETE FROM incidents WHERE id = $1", incident_id)
        await svc.close()
        await pool.close()


def test_full_incident_workflow(monkeypatch):
    asyncio.run(scenario(monkeypatch))
