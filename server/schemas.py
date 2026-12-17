"""Request/response schemas for the HTTP API."""

from __future__ import annotations

from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=1)
    domain: str = "reinforcement_learning"


class SessionCreate(BaseModel):
    max_iterations: int | None = Field(default=None, ge=1, le=100)
    budget_limit_usd: float | None = Field(default=None, gt=0)
    time_limit_seconds: int | None = Field(default=None, gt=0)
    model_mode: str | None = None


class RunRequest(BaseModel):
    smoke: bool = True
    max_steps: int | None = Field(default=None, ge=1, le=100)


class ApprovalDecision(BaseModel):
    approve: bool
    decided_by: str = Field(default="human:api", min_length=1, max_length=120)
    note: str = ""


class EmergencyStopRequest(BaseModel):
    engaged: bool
    reason: str = ""
