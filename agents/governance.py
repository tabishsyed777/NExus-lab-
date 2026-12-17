"""Governance agents: Principal Investigator and Safety & Compliance."""

from __future__ import annotations

from typing import Any

from agents.base import AgentContext, AgentResult, BaseAgent
from agents.protocol import ArtifactRef, TaskEnvelope, UncertaintyLevel
from database.models import AuditEvent, ResearchQuestion
from safety.controls import is_emergency_stopped
from safety.screening import SafetyDecision, screen_objective


class PrincipalInvestigator(BaseAgent):
    agent_id = "PI"
    order = 1
    name = "Principal Investigator"
    role = (
        "Master orchestrator: interprets the objective, defines questions, allocates agents "
        "and budgets, resolves disagreements and validates conclusions."
    )
    capabilities = (
        "planning",
        "coordination",
        "budgeting",
        "conflict_resolution",
        "conclusion_validation",
    )

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type == "interpret_objective":
            return self._interpret(task, ctx)
        if task.task_type == "validate_conclusions":
            return self._validate_conclusions(task, ctx)
        raise ValueError(f"PI does not handle task type: {task.task_type}")

    # -- planning -----------------------------------------------------------
    def _derive_questions(self, objective: str) -> list[str]:
        text = objective.lower()
        if "reinforcement learning" in text or "rl " in text or "policy" in text:
            return [
                "How do learned policies (PPO, DQN) compare with random and heuristic "
                "baselines as environmental complexity increases?",
                "How does observation noise affect the performance of each algorithm?",
                "Which algorithm is most sample-efficient under an equal episode budget?",
            ]
        return [
            f"What are the primary factors influencing: {objective}?",
            "Which factors can be manipulated experimentally with measurable outcomes?",
            "What would falsify the leading explanation?",
        ]

    def _interpret(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        state: dict[str, Any] = ctx.service("state")
        questions = self._derive_questions(ctx.objective)
        rows = []
        for question in questions:
            row = ResearchQuestion(session_id=ctx.session_id, question=question)
            ctx.db.add(row)
            ctx.db.flush()
            rows.append({"id": row.id, "question": question})
        state["research_questions"] = rows
        state["roadmap"] = [
            "safety_review",
            "literature_review",
            "gap_discovery",
            "hypothesis_generation",
            "experiment_design",
            "experiment_approval",
            "data_preparation",
            "code_generation",
            "sandbox_execution",
            "statistical_analysis",
            "critical_review",
            "replication",
            "conclusion_validation",
            "report_generation",
            "research_memory_update",
        ]
        artifact = ctx.artifacts.save_json(
            "plan",
            "research_plan.json",
            {
                "objective": ctx.objective,
                "research_questions": rows,
                "roadmap": state["roadmap"],
                "note": "Questions are derived from the objective, not from external literature.",
            },
            metadata={"agent": self.agent_id},
        )
        return AgentResult(
            summary=f"Interpreted objective and defined {len(rows)} research questions.",
            payload={"research_questions": rows, "roadmap": state["roadmap"]},
            output_refs=[ArtifactRef(kind="plan", ref=artifact.id, sha256=artifact.sha256)],
            uncertainty=self.uncertainty(
                UncertaintyLevel.LOW,
                "Questions are derived heuristically from the objective.",
                ["No literature grounding yet; questions may need revision after gap discovery."],
            ),
            decision_summary="Proceed to safety review.",
        )

    # -- conclusion validation ---------------------------------------------
    def _validate_conclusions(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        state: dict[str, Any] = ctx.service("state")
        analysis = state.get("analysis", {}) or {}
        replication = state.get("replication", {}) or {}
        classification = replication.get("classification")
        claims = analysis.get("claims", [])
        supported = [c for c in claims if c.get("supported") is True]

        labels: dict[str, str] = {}
        for claim in claims:
            claim_id = claim["id"]
            if claim.get("supported") is True:
                if classification == "successfully_replicated":
                    labels[claim_id] = "CONFIRMED"
                elif classification in ("not_replicated",):
                    labels[claim_id] = "FAILED"
                elif classification == "partially_replicated":
                    labels[claim_id] = "INFERRED"
                else:
                    labels[claim_id] = "UNVERIFIED"
            elif claim.get("supported") is False:
                labels[claim_id] = "FAILED"
            else:
                labels[claim_id] = "UNVERIFIED"

        decision = "proceed_to_report"
        rationale = "Evidence supports at least one claim."
        if not supported and classification in (None, "insufficient_evidence"):
            decision = "insufficient_evidence"
            rationale = "No supported claim and no successful replication; report cannot assert findings."

        payload = {
            "decision": decision,
            "rationale": rationale,
            "replication_classification": classification,
            "claim_labels": labels,
            "supported_claims": [c["id"] for c in supported],
            "unsupported_claims": [c["id"] for c in claims if c.get("supported") is not True],
            "labels_legend": {
                "CONFIRMED": "supported by experiment and successfully replicated",
                "INFERRED": "supported by experiment, replication partial or pending",
                "UNVERIFIED": "not statistically supported",
                "FAILED": "contradicted or failed to replicate",
            },
        }
        state["conclusions"] = payload
        artifact = ctx.artifacts.save_json(
            "conclusions", "conclusion_validation.json", payload, metadata={"agent": self.agent_id}
        )
        return AgentResult(
            summary=f"Conclusion validation: {decision} ({len(supported)} supported claim(s)).",
            payload=payload,
            output_refs=[ArtifactRef(kind="conclusions", ref=artifact.id, sha256=artifact.sha256)],
            approved=decision == "proceed_to_report",
            uncertainty=self.uncertainty(
                UncertaintyLevel.MEDIUM,
                "Labels depend on replication classification and statistical support.",
                ["Small per-cell samples", "Single environment family"],
            ),
            decision_summary=rationale,
        )


class SafetyComplianceAgent(BaseAgent):
    agent_id = "SAFETY"
    order = 14
    name = "Research Safety and Compliance Agent"
    role = (
        "Screens objectives, enforces sandbox and budget restrictions, validates dataset "
        "permissions and requires human approval for sensitive operations."
    )
    capabilities = ("safety_screening", "policy_enforcement", "budget_control", "approval_gating")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type == "safety_review":
            return self._review(task, ctx)
        if task.task_type == "enforce_controls":
            return self._enforce(task, ctx)
        raise ValueError(f"SAFETY does not handle task type: {task.task_type}")

    def _review(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        state: dict[str, Any] = ctx.service("state")
        verdict = screen_objective(ctx.objective)
        sandbox = ctx.settings.sandbox
        policies = {
            "sandbox_backend": sandbox.backend,
            "network_allowed_in_sandbox": sandbox.allow_network,
            "experiment_approval_required": ctx.settings.research.require_experiment_approval,
            "deadlines_enforced": True,
            "budget_usd": ctx.settings.research.budget_usd,
            "policy_notes": [
                "Generated code is static-validated and executed only inside the sandbox.",
                "No host Docker socket or host credentials are exposed to experiments.",
                "High-risk objectives are blocked or require human approval.",
            ],
        }
        state["safety_verdict"] = verdict.to_dict()
        state["safety_policies"] = policies
        payload = {"verdict": verdict.to_dict(), "policies": policies}
        artifact = ctx.artifacts.save_json(
            "safety", "safety_review.json", payload, metadata={"agent": self.agent_id}
        )
        blocked = verdict.decision == SafetyDecision.BLOCK
        needs_approval = verdict.decision == SafetyDecision.REQUIRE_APPROVAL
        ctx.db.add(
            AuditEvent(
                session_id=ctx.session_id,
                actor=self.agent_id,
                action="safety.review",
                object_type="research_session",
                object_id=ctx.session_id,
                detail={"decision": verdict.decision.value, "categories": verdict.categories},
            )
        )
        return AgentResult(
            summary=f"Safety review: {verdict.decision.value}.",
            payload={**payload, "requires_approval": needs_approval, "terminate": blocked},
            output_refs=[ArtifactRef(kind="safety", ref=artifact.id, sha256=artifact.sha256)],
            approved=not blocked,
            uncertainty=self.uncertainty(
                UncertaintyLevel.LOW,
                "Rule-based screen; human review remains authoritative.",
                ["Heuristic keyword screen can miss context."],
            ),
            decision_summary=verdict.rationale,
        )

    def _enforce(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        stopped = is_emergency_stopped(ctx.db)
        payload = {"emergency_stop": stopped, "action": "halt" if stopped else "continue"}
        artifact = ctx.artifacts.save_json(
            "safety", f"controls_{task.task_id}.json", payload, metadata={"agent": self.agent_id}
        )
        return AgentResult(
            summary="Emergency stop engaged." if stopped else "Controls nominal.",
            payload=payload,
            output_refs=[ArtifactRef(kind="safety", ref=artifact.id, sha256=artifact.sha256)],
            approved=not stopped,
            uncertainty=self.uncertainty(UncertaintyLevel.LOW, "Direct flag check."),
        )
