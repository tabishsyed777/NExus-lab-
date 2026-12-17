"""Research lifecycle state machine."""

from __future__ import annotations

from orchestration.lifecycle import (
    MAIN_PATH,
    SIDE_STATES,
    STEP_PLAN,
    TERMINAL_STATES,
    ResearchState,
    is_terminal,
    next_state,
    state_sequence,
)


def test_main_path_shape():
    assert MAIN_PATH[0] == ResearchState.OBJECTIVE_RECEIVED
    assert MAIN_PATH[-1] == ResearchState.COMPLETED
    assert len(MAIN_PATH) == len(set(MAIN_PATH))


def test_next_state_walks_the_main_path():
    for current, expected in zip(MAIN_PATH, MAIN_PATH[1:], strict=False):
        assert next_state(current) == expected
    assert next_state(ResearchState.COMPLETED) is None
    assert next_state(ResearchState.PAUSED) is None


def test_terminal_and_side_states():
    for state in TERMINAL_STATES:
        assert is_terminal(state)
        assert next_state(state) is None
    for state in SIDE_STATES:
        assert not is_terminal(state)
    assert is_terminal(ResearchState.INSUFFICIENT_EVIDENCE)


def test_step_plan_covers_main_path():
    assert set(STEP_PLAN) <= set(MAIN_PATH)
    # approval gate and terminal state are intentionally not agent steps
    assert set(MAIN_PATH) - set(STEP_PLAN) == {
        ResearchState.EXPERIMENT_APPROVAL,
        ResearchState.COMPLETED,
    }
    agent_ids = {agent for agent, _ in STEP_PLAN.values()}
    assert len(agent_ids) == 14  # 14 of the 15 agents are on the main path


def test_state_sequence_serializable():
    sequence = state_sequence()
    assert sequence == [s.value for s in MAIN_PATH]
    assert all(isinstance(s, str) for s in sequence)
