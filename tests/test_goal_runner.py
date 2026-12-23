"""The headless Goal runner reports a Goal together with its own outcome."""

from __future__ import annotations

import asyncio
import io
from types import SimpleNamespace

import cli.goal_runner as goal_runner
from cli.service_catalogs import ServiceGoals
from core.application.views import goal_outcome_view, thread_goal_view
from core.domain.approval import ApprovalStatus
from core.domain.thread_goal import (
    GoalDecisionSource,
    GoalOutcome,
    ThreadGoal,
    ThreadGoalStatus,
)


def test_resuming_a_completed_goal_returns_its_own_outcome(monkeypatch) -> None:
    completed = ThreadGoal(
        id="goal_000000000000000000000001",
        thread_id="session-1",
        objective="Ship the parser",
        status=ThreadGoalStatus.COMPLETE,
    )
    outcome = GoalOutcome(
        status=ThreadGoalStatus.COMPLETE,
        reason="Shipped.",
        source=GoalDecisionSource.AGENT,
        decided_by_turn_id=None,
        decided_at=completed.updated_at,
    )
    # Another client reopens the Goal right after the runner first reads it.
    states = [
        {"goal": thread_goal_view(completed), "outcome": goal_outcome_view(outcome)},
        {
            "goal": thread_goal_view(
                ThreadGoal(
                    id=completed.id,
                    thread_id=completed.thread_id,
                    objective=completed.objective,
                    status=ThreadGoalStatus.ACTIVE,
                )
            ),
            "outcome": None,
        },
    ]

    class Rpc:
        def call(self, method, params):
            assert method == "thread/goal/get"
            return states.pop(0) if len(states) > 1 else states[0]

    class Client:
        def __init__(self, **_kwargs) -> None:
            self.thread = SimpleNamespace(id="session-1")
            self.workspace = "/ws"
            self.goals = ServiceGoals(Rpc())

        async def close(self) -> None:
            return None

    monkeypatch.setattr(goal_runner, "ServiceThreadClient", Client)

    result = asyncio.run(
        goal_runner.resume_goal(goal_runner.GoalResumeOptions(session_id="session-1"))
    )

    assert result.goal.status is ThreadGoalStatus.COMPLETE
    assert result.outcome is not None and result.outcome.reason == "Shipped."


def test_an_unanswerable_approval_is_denied_instead_of_waited_on(monkeypatch) -> None:
    """A headless Goal run must deny an approval nobody can answer, like exec."""
    active = ThreadGoal(
        id="goal_000000000000000000000002",
        thread_id="session-1",
        objective="Ship the parser",
        status=ThreadGoalStatus.ACTIVE,
    )
    completed = ThreadGoal(
        id=active.id,
        thread_id=active.thread_id,
        objective=active.objective,
        status=ThreadGoalStatus.COMPLETE,
    )
    approval = SimpleNamespace(
        id="apr_000000000000000000000001", request={"toolName": "bash"}
    )
    decisions = []

    class Rpc:
        polls = 0

        def call(self, method, params):
            if method == "thread/goal/continue":
                return {
                    "goal": thread_goal_view(active),
                    "disposition": "alreadyRunning",
                    "turnId": "turn_000000000000000000000001",
                }
            assert method == "thread/goal/get"
            if not decisions:
                Rpc.polls += 1
                if Rpc.polls > 3:
                    raise AssertionError(
                        "the Goal runner kept polling while an approval was pending"
                    )
                return {
                    "goal": thread_goal_view(active),
                    "executionSettled": False,
                    "outcome": None,
                }
            return {
                "goal": thread_goal_view(completed),
                "executionSettled": True,
                "outcome": None,
            }

    class Client:
        def __init__(self, **_kwargs) -> None:
            self.thread = SimpleNamespace(id="session-1")
            self.workspace = "/ws"
            self.goals = ServiceGoals(Rpc())
            self.rpc = Rpc()
            self.pending = approval

        def drain_events(self) -> None:
            return None

        def pending_approval(self):
            return self.pending

        def respond_to_approval(self, approval_id, decision) -> None:
            decisions.append((approval_id, decision))
            self.pending = None

        async def close(self) -> None:
            return None

    monkeypatch.setattr(goal_runner, "ServiceThreadClient", Client)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))

    result = asyncio.run(
        goal_runner.resume_goal(goal_runner.GoalResumeOptions(session_id="session-1"))
    )

    assert result.goal.status is ThreadGoalStatus.COMPLETE
    assert decisions == [(approval.id, ApprovalStatus.DENIED)]
