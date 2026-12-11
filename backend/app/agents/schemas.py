"""Structured outputs the agents must produce. They are submitted through a final tool
call, validated here, and the model gets the validation error back if it is wrong."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

FaultType = Literal["bearing_wear", "overheating", "electrical_fault", "misalignment", "sensor_failure", "other"]


class Diagnosis(BaseModel):
    """Submit the final diagnosis for this machine."""

    fault_type: FaultType = Field(description="Most likely fault category")
    confidence: float = Field(ge=0, le=1, description="0 to 1")
    summary: str = Field(description="One sentence a supervisor can read in five seconds")
    root_cause: str = Field(description="Most likely physical cause, e.g. 'lubricant breakdown in drive-end bearing'")
    evidence: list[str] = Field(min_length=1, max_length=6, description="Observations that support the diagnosis")
    urgency: Literal["monitor", "plan_repair", "repair_now", "stop_now"]
    sources: list[str] = Field(default_factory=list, description="Document titles or sections you relied on")


class PartLine(BaseModel):
    part_number: str
    quantity: int = Field(ge=1, le=20)


class WorkOrderDraft(BaseModel):
    """Submit the work order draft for supervisor approval."""

    title: str = Field(description="Short, e.g. 'Replace drive-end bearings on Coolant Pump 2'")
    priority: Literal["low", "medium", "high", "urgent"]
    stop_machine: bool = Field(description="True only if the machine must be stopped before the repair")
    steps: list[str] = Field(min_length=2, max_length=10, description="Ordered repair steps, first step is safety/LOTO")
    parts: list[PartLine] = Field(default_factory=list, description="Only real part numbers from the manual")
    technician_id: int | None = Field(description="id from find_technicians")
    estimated_hours: float = Field(gt=0, le=72)
    safety_notes: str
    rationale: str = Field(description="Why this plan and priority, in one or two sentences")


class SupervisorDecision(BaseModel):
    action: Literal["approve", "revise", "reject"]
    note: str = ""
    by: str = "supervisor"


class Completion(BaseModel):
    notes: str = ""
    by: str = "technician"
