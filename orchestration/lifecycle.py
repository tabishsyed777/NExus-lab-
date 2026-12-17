"""Research lifecycle state machine.

Implements the states and transitions of the NEXUS LAB research loop, with
explicit terminal states and side states (PAUSED, APPROVAL_REQUIRED, ...).
"""

from __future__ import annotations

from enum import StrEnum


class ResearchState(StrEnum):
    OBJECTIVE_RECEIVED = "OBJECTIVE_RECEIVED"
    SAFETY_REVIEW = "SAFETY_REVIEW"
    LITERATURE_REVIEW = "LITERATURE_REVIEW"
    GAP_DISCOVERY = "GAP_DISCOVERY"
    HYPOTHESIS_GENERATION = "HYPOTHESIS_GENERATION"
    EXPERIMENT_DESIGN = "EXPERIMENT_DESIGN"
    EXPERIMENT_APPROVAL = "EXPERIMENT_APPROVAL"
    DATA_PREPARATION = "DATA_PREPARATION"
    CODE_GENERATION = "CODE_GENERATION"
    SANDBOX_EXECUTION = "SANDBOX_EXECUTION"
    STATISTICAL_ANALYSIS = "STATISTICAL_ANALYSIS"
    CRITICAL_REVIEW = "CRITICAL_REVIEW"
    REPLICATION = "REPLICATION"
    CONCLUSION_VALIDATION = "CONCLUSION_VALIDATION"
    REPORT_GENERATION = "REPORT_GENERATION"
    RESEARCH_MEMORY_UPDATE = "RESEARCH_MEMORY_UPDATE"
    COMPLETED = "COMPLETED"
    # side / terminal states
    PAUSED = "PAUSED"
    CANCELLED = "CANCELLED"
    FAILED = "FAILED"
    BUDGET_EXCEEDED = "BUDGET_EXCEEDED"
    APPROVAL_REQUIRED = "APPROVAL_REQUIRED"
    INSUFFICIENT_EVIDENCE = "INSUFFICIENT_EVIDENCE"


MAIN_PATH: list[ResearchState] = [
    ResearchState.OBJECTIVE_RECEIVED,
    ResearchState.SAFETY_REVIEW,
    ResearchState.LITERATURE_REVIEW,
    ResearchState.GAP_DISCOVERY,
    ResearchState.HYPOTHESIS_GENERATION,
    ResearchState.EXPERIMENT_DESIGN,
    ResearchState.EXPERIMENT_APPROVAL,
    ResearchState.DATA_PREPARATION,
    ResearchState.CODE_GENERATION,
    ResearchState.SANDBOX_EXECUTION,
    ResearchState.STATISTICAL_ANALYSIS,
    ResearchState.CRITICAL_REVIEW,
    ResearchState.REPLICATION,
    ResearchState.CONCLUSION_VALIDATION,
    ResearchState.REPORT_GENERATION,
    ResearchState.RESEARCH_MEMORY_UPDATE,
    ResearchState.COMPLETED,
]

TERMINAL_STATES = {
    ResearchState.COMPLETED,
    ResearchState.CANCELLED,
    ResearchState.FAILED,
    ResearchState.BUDGET_EXCEEDED,
    ResearchState.INSUFFICIENT_EVIDENCE,
}

SIDE_STATES = {ResearchState.PAUSED, ResearchState.APPROVAL_REQUIRED}

#: state -> (agent id, task type)
STEP_PLAN: dict[ResearchState, tuple[str, str]] = {
    ResearchState.OBJECTIVE_RECEIVED: ("PI", "interpret_objective"),
    ResearchState.SAFETY_REVIEW: ("SAFETY", "safety_review"),
    ResearchState.LITERATURE_REVIEW: ("LITERATURE", "literature_review"),
    ResearchState.GAP_DISCOVERY: ("GAP", "gap_discovery"),
    ResearchState.HYPOTHESIS_GENERATION: ("HYPOTHESIS", "hypothesis_generation"),
    ResearchState.EXPERIMENT_DESIGN: ("DESIGN", "experiment_design"),
    ResearchState.DATA_PREPARATION: ("DATA", "data_preparation"),
    ResearchState.CODE_GENERATION: ("CODEGEN", "code_generation"),
    ResearchState.SANDBOX_EXECUTION: ("EXECUTION", "sandbox_execution"),
    ResearchState.STATISTICAL_ANALYSIS: ("STATS", "statistical_analysis"),
    ResearchState.CRITICAL_REVIEW: ("CRITIC", "critical_review"),
    ResearchState.REPLICATION: ("REPLICATION", "replication"),
    ResearchState.CONCLUSION_VALIDATION: ("PI", "validate_conclusions"),
    ResearchState.REPORT_GENERATION: ("REPORT", "report_generation"),
    ResearchState.RESEARCH_MEMORY_UPDATE: ("MEMORY", "memory_update"),
}


def next_state(state: ResearchState) -> ResearchState | None:
    try:
        index = MAIN_PATH.index(state)
    except ValueError:
        return None
    return MAIN_PATH[index + 1] if index + 1 < len(MAIN_PATH) else None


def is_terminal(state: ResearchState) -> bool:
    return state in TERMINAL_STATES


def state_sequence() -> list[str]:
    return [s.value for s in MAIN_PATH]
