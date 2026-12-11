"""The FactoryMind incident workflow as a LangGraph state machine.

    triage ─► diagnose ─► plan ─► approval (human) ──approve──► execute ─► await_completion (human) ─► report ─► END
                            ▲            │
                            └──revise────┤
                                         └──reject──► close_rejected ─► END

- triage            deterministic context gathering (no LLM)
- diagnose          Diagnosis agent: knowledge search + sensor history tools -> structured Diagnosis
- plan              Planner agent: knowledge search + parts + technicians tools -> WorkOrderDraft
- approval          interrupt(): waits for the supervisor (approve / revise with feedback / reject)
- execute           reserves spare parts, assigns the technician
- await_completion  interrupt(): waits for the technician to report the job done
- report            Reporter agent writes the incident report and adds it to the knowledge base

State is checkpointed in Postgres, so an incident waiting for approval survives restarts.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Awaitable, Callable
from typing import TypedDict

import asyncpg
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt

from ..anomaly.monitor import Monitor
from ..knowledge.store import KnowledgeBase
from . import prompts
from .context import build_context, context_to_text
from .llm import get_llm
from .loop import compact_json, run_tool_agent
from .schemas import Diagnosis, WorkOrderDraft
from .tools import build_tools
from .trace import Tracer

log = logging.getLogger("agents.graph")


class IncidentState(TypedDict, total=False):
    incident_id: int
    machine_id: str
    context: dict
    context_text: str
    diagnosis: dict
    work_order_id: int
    revision: int
    feedback: str | None
    decision: dict
    completion: dict
    report: str


class Deps:
    def __init__(self, pool: asyncpg.Pool, kb: KnowledgeBase, monitor: Monitor, machines: dict[str, dict],
                 set_status: Callable[..., Awaitable[None]], on_diagnosis: Callable[[int, dict], Awaitable[None]]):
        self.pool = pool
        self.kb = kb
        self.monitor = monitor
        self.machines = machines
        self.set_status = set_status
        self.on_diagnosis = on_diagnosis


def build_graph(deps: Deps) -> StateGraph:
    pool = deps.pool

    def tracer(state: IncidentState) -> Tracer:
        return Tracer(pool, state["incident_id"])

    # ---------------- nodes ----------------
    async def triage(state: IncidentState) -> dict:
        machine = deps.machines[state["machine_id"]]
        ctx = await build_context(pool, deps.monitor, machine)
        text = context_to_text(ctx)
        await tracer(state).log("triage", "output", "context", {"text": text})
        return {"context": ctx, "context_text": text, "revision": 0}

    async def diagnose(state: IncidentState) -> dict:
        t = tracer(state)
        tools = build_tools(pool, deps.kb, state["machine_id"])
        result = await run_tool_agent(
            get_llm(), agent="diagnosis", tracer=t,
            system=prompts.DIAGNOSIS_SYSTEM,
            prompt=prompts.DIAGNOSIS_PROMPT.format(context=state["context_text"]),
            tools=[tools["search_knowledge"], tools["get_sensor_trend"]],
            output=Diagnosis, submit_name="submit_diagnosis",
        )
        diagnosis = result.model_dump()
        await pool.execute("UPDATE incidents SET diagnosis = $2::jsonb, updated_at = now() WHERE id = $1",
                           state["incident_id"], json.dumps(diagnosis))
        await deps.on_diagnosis(state["incident_id"], diagnosis)
        return {"diagnosis": diagnosis}

    async def plan(state: IncidentState) -> dict:
        t = tracer(state)
        tools = build_tools(pool, deps.kb, state["machine_id"])
        machine = deps.machines[state["machine_id"]]
        revision = state.get("revision", 0) + 1

        revision_text = ""
        if revision > 1 and state.get("work_order_id"):
            prev = await pool.fetchrow(
                "SELECT title, priority, stop_machine, steps, parts, technician_id, estimated_hours "
                "FROM work_orders WHERE id = $1", state["work_order_id"])
            revision_text = prompts.PLANNER_REVISION.format(
                revision=revision, previous=compact_json(dict(prev)), feedback=state.get("feedback") or "")

        async def validate(draft: WorkOrderDraft) -> str | None:
            problems = []
            if draft.parts:
                known = {r["part_number"] for r in await pool.fetch(
                    "SELECT part_number FROM parts_inventory WHERE part_number = ANY($1::text[])",
                    [p.part_number.upper() for p in draft.parts])}
                unknown = [p.part_number for p in draft.parts if p.part_number.upper() not in known]
                if unknown:
                    problems.append(f"unknown part numbers {unknown} (use check_parts; only real part numbers)")
            if draft.technician_id is not None and not await pool.fetchval(
                    "SELECT 1 FROM technicians WHERE id = $1", draft.technician_id):
                problems.append(f"technician id {draft.technician_id} does not exist (use find_technicians)")
            return "; ".join(problems) or None

        draft = await run_tool_agent(
            get_llm(), agent="planner", tracer=t,
            system=prompts.PLANNER_SYSTEM,
            prompt=prompts.PLANNER_PROMPT.format(
                machine=f"{machine['name']} ({machine['id']}), type {machine['type']}, {machine['location']}",
                diagnosis=compact_json(state["diagnosis"]), revision=revision_text),
            tools=[tools["search_knowledge"], tools["check_parts"], tools["find_technicians"]],
            output=WorkOrderDraft, submit_name="submit_work_order", validate=validate,
        )

        stock = {r["part_number"]: r["available"] for r in await pool.fetch(
            "SELECT part_number, quantity - reserved AS available FROM parts_inventory "
            "WHERE part_number = ANY($1::text[])", [p.part_number.upper() for p in draft.parts])}
        parts = [{"part_number": p.part_number.upper(), "quantity": p.quantity,
                  "in_stock": stock.get(p.part_number.upper(), 0) >= p.quantity} for p in draft.parts]

        async with pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "UPDATE work_orders SET status = 'superseded' WHERE incident_id = $1 AND status = 'pending_approval'",
                state["incident_id"])
            wo_id = await conn.fetchval(
                """
                INSERT INTO work_orders (incident_id, machine_id, revision, title, priority, status, stop_machine,
                                         steps, parts, technician_id, estimated_hours, safety_notes)
                VALUES ($1, $2, $3, $4, $5, 'pending_approval', $6, $7::jsonb, $8::jsonb, $9, $10, $11)
                RETURNING id
                """,
                state["incident_id"], state["machine_id"], revision, draft.title, draft.priority, draft.stop_machine,
                json.dumps(draft.steps), json.dumps(parts), draft.technician_id, draft.estimated_hours,
                draft.safety_notes,
            )
        await deps.set_status(state["incident_id"], "awaiting_approval")
        return {"work_order_id": wo_id, "revision": revision, "feedback": None}

    async def approval(state: IncidentState) -> dict:
        # Pauses the graph here. The API resumes it with Command(resume={...}).
        decision = interrupt({"kind": "approval", "work_order_id": state["work_order_id"]})
        action, note, by = decision["action"], decision.get("note", ""), decision.get("by", "supervisor")
        status = {"approve": "approved", "revise": "superseded", "reject": "rejected"}[action]
        await pool.execute(
            "UPDATE work_orders SET status = $2, decision_note = $3, decided_at = now(), decided_by = $4 WHERE id = $1",
            state["work_order_id"], status, note or None, by)
        await tracer(state).log("supervisor", "decision", action, {"note": note, "by": by,
                                                                   "work_order_id": state["work_order_id"]})
        update: dict = {"decision": decision}
        if action == "revise":
            update["feedback"] = note
            await deps.set_status(state["incident_id"], "investigating")
        return update

    async def execute(state: IncidentState) -> dict:
        wo = await pool.fetchrow("SELECT parts FROM work_orders WHERE id = $1", state["work_order_id"])
        parts = json.loads(wo["parts"]) if isinstance(wo["parts"], str) else wo["parts"]
        reserved, short = [], []
        async with pool.acquire() as conn, conn.transaction():
            for p in parts:
                ok = await conn.fetchval(
                    "UPDATE parts_inventory SET reserved = reserved + $2 "
                    "WHERE part_number = $1 AND quantity - reserved >= $2 RETURNING 1",
                    p["part_number"], p["quantity"])
                (reserved if ok else short).append(p["part_number"])
        await tracer(state).log("system", "info", "parts_reserved", {"reserved": reserved, "to_order": short})
        await deps.set_status(state["incident_id"], "approved")
        return {}

    async def await_completion(state: IncidentState) -> dict:
        completion = interrupt({"kind": "completion", "work_order_id": state["work_order_id"]})
        wo = await pool.fetchrow("SELECT parts FROM work_orders WHERE id = $1", state["work_order_id"])
        parts = json.loads(wo["parts"]) if isinstance(wo["parts"], str) else wo["parts"]
        async with pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "UPDATE work_orders SET status = 'completed', completed_at = now(), completed_by = $2 WHERE id = $1",
                state["work_order_id"], completion.get("by"))
            for p in parts:  # consume what was reserved
                await conn.execute(
                    "UPDATE parts_inventory SET quantity = greatest(quantity - $2, 0), "
                    "reserved = greatest(reserved - $2, 0) WHERE part_number = $1 AND reserved >= $2",
                    p["part_number"], p["quantity"])
        await tracer(state).log("technician", "decision", "completed", completion)
        return {"completion": completion}

    async def report(state: IncidentState) -> dict:
        t = tracer(state)
        incident = await pool.fetchrow("SELECT * FROM incidents WHERE id = $1", state["incident_id"])
        wo = await pool.fetchrow(
            "SELECT w.*, t.name AS technician FROM work_orders w LEFT JOIN technicians t ON t.id = w.technician_id "
            "WHERE w.id = $1", state["work_order_id"])
        machine = deps.machines[state["machine_id"]]
        facts = {
            "incident": f"FM-{incident['id']}",
            "machine": f"{machine['name']} ({machine['id']}), {machine['type']}, {machine['location']}",
            "opened_at": incident["created_at"].isoformat(timespec="minutes"),
            "observations": state["context_text"],
            "diagnosis": state["diagnosis"],
            "work_order": {k: wo[k] for k in ("title", "priority", "stop_machine", "steps", "parts",
                                              "technician", "estimated_hours")},
            "supervisor_note": (state.get("decision") or {}).get("note"),
            "completion_notes": (state.get("completion") or {}).get("notes"),
        }
        llm = get_llm(temperature=0.2)
        ai = await llm.ainvoke([SystemMessage(prompts.REPORTER_SYSTEM),
                                HumanMessage(prompts.REPORTER_PROMPT.format(facts=compact_json(facts)))])
        text = str(ai.content).strip()
        tokens = (ai.usage_metadata or {}).get("total_tokens")
        await t.log("reporter", "output", "incident_report", {"markdown": text}, tokens=tokens)

        title = f"Incident report FM-{incident['id']}: {machine['name']}, {state['diagnosis']['fault_type'].replace('_', ' ')}"
        try:
            await deps.kb.index_agent_document(f"agent-incident-{incident['id']}", title, "incident",
                                               machine["type"], f"# {title}\n\n{text}")
            await t.log("reporter", "info", "indexed", {"slug": f"agent-incident-{incident['id']}"})
        except Exception as exc:  # the report is still saved even if indexing fails
            await t.log("reporter", "error", "index_failed", {"error": str(exc)})
        await pool.execute("UPDATE incidents SET report = $2 WHERE id = $1", state["incident_id"], text)
        await deps.set_status(state["incident_id"], "completed")
        return {"report": text}

    async def close_rejected(state: IncidentState) -> dict:
        await deps.set_status(state["incident_id"], "rejected")
        return {}

    def after_approval(state: IncidentState) -> str:
        return {"approve": "execute", "revise": "plan", "reject": "close_rejected"}[state["decision"]["action"]]

    # ---------------- wiring ----------------
    g = StateGraph(IncidentState)
    for name, fn in [("triage", triage), ("diagnose", diagnose), ("plan", plan), ("approval", approval),
                     ("execute", execute), ("await_completion", await_completion), ("report", report),
                     ("close_rejected", close_rejected)]:
        g.add_node(name, fn)
    g.add_edge(START, "triage")
    g.add_edge("triage", "diagnose")
    g.add_edge("diagnose", "plan")
    g.add_edge("plan", "approval")
    g.add_conditional_edges("approval", after_approval, ["execute", "plan", "close_rejected"])
    g.add_edge("execute", "await_completion")
    g.add_edge("await_completion", "report")
    g.add_edge("report", END)
    g.add_edge("close_rejected", END)
    return g
