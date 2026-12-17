"""Meta-learning and optimization agent.

Analyzes measured workflow performance and proposes improvements. It never
modifies production agents or safety policies: proposals are stored as
candidate policies that require evaluation and human approval.
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

from agents.base import AgentContext, AgentResult, BaseAgent
from agents.protocol import ArtifactRef, TaskEnvelope, UncertaintyLevel
from database.models import AgentTask, OptimizationPolicy


class MetaLearningAgent(BaseAgent):
    agent_id = "META"
    order = 15
    name = "Meta-Learning and Optimization Agent"
    role = "Improves orchestration strategies from measured history, with controlled promotion."
    capabilities = ("workflow_analysis", "policy_proposal", "resource_optimization")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "analyze_workflow":
            raise ValueError(f"META does not handle task type: {task.task_type}")
        tasks = list(
            ctx.db.scalars(
                select(AgentTask).where(AgentTask.session_id == ctx.session_id)
            )
        )
        per_agent: dict[str, dict[str, Any]] = {}
        for t in tasks:
            stats = per_agent.setdefault(
                t.agent_id, {"tasks": 0, "failed": 0, "total_duration_s": 0.0}
            )
            stats["tasks"] += 1
            stats["failed"] += 1 if t.status == "failed" else 0
            stats["total_duration_s"] += t.duration_s or 0.0
        for stats in per_agent.values():
            stats["avg_duration_s"] = round(
                stats["total_duration_s"] / stats["tasks"], 3
            ) if stats["tasks"] else 0.0
            stats["failure_rate"] = round(stats["failed"] / stats["tasks"], 3) if stats["tasks"] else 0.0

        proposals: list[dict[str, Any]] = []
        slowest = sorted(per_agent.items(), key=lambda kv: kv[1]["avg_duration_s"], reverse=True)
        if slowest and slowest[0][1]["avg_duration_s"] > 5:
            proposals.append(
                {
                    "proposal": f"Cap {slowest[0][0]} tasks at the smallest sufficient budget.",
                    "evidence": {"avg_duration_s": slowest[0][1]["avg_duration_s"]},
                    "expected_effect": "Reduce wasted execution time.",
                    "risk": "May reduce statistical power if budgets shrink.",
                }
            )
        flaky = [(a, s) for a, s in per_agent.items() if s["failure_rate"] > 0.2 and s["tasks"] >= 3]
        for agent_id, stats in flaky:
            proposals.append(
                {
                    "proposal": f"Add a retry/dead-letter review for {agent_id}.",
                    "evidence": {"failure_rate": stats["failure_rate"], "tasks": stats["tasks"]},
                    "expected_effect": "Fewer dead-lettered tasks.",
                    "risk": "Retries can mask systematic bugs.",
                }
            )
        if not proposals:
            proposals.append(
                {
                    "proposal": "No workflow change justified by the measured history yet.",
                    "evidence": per_agent,
                    "expected_effect": "none",
                    "risk": "none",
                }
            )

        policy_ids = []
        for proposal in proposals:
            policy = OptimizationPolicy(
                name="workflow_proposal",
                kind="workflow_proposal",
                metrics={"evidence": proposal["evidence"], "session_id": ctx.session_id},
                parameters=proposal,
                status="candidate",
            )
            ctx.db.add(policy)
            ctx.db.flush()
            policy_ids.append(policy.id)

        payload = {
            "agent_performance": per_agent,
            "proposals": proposals,
            "candidate_policy_ids": policy_ids,
            "promotion_rule": (
                "Proposals are evaluated in isolation and compared against a baseline; "
                "nothing is promoted without human approval."
            ),
        }
        artifact = ctx.artifacts.save_json(
            "meta", "workflow_proposals.json", payload, metadata={"agent": self.agent_id}
        )
        return AgentResult(
            summary=f"Analyzed {len(tasks)} task(s) and produced {len(proposals)} proposal(s).",
            payload=payload,
            output_refs=[ArtifactRef(kind="meta", ref=artifact.id, sha256=artifact.sha256)],
            uncertainty=self.uncertainty(
                UncertaintyLevel.MEDIUM,
                "Proposals are based on one session's measurements.",
                ["Small sample of tasks", "No counterfactual evaluation yet"],
            ),
            decision_summary="Proposals stored as candidates only; no production change applied.",
        )
