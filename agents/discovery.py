"""Discovery agents: literature review, gap discovery, hypothesis generation
and experiment design."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from agents.base import AgentContext, AgentResult, BaseAgent
from agents.protocol import ArtifactRef, TaskEnvelope, UncertaintyLevel
from configs.settings import PROJECT_ROOT
from database.models import Citation, ExperimentSpec, Hypothesis
from experiments.codegen import spec_hash
from experiments.specs import (
    ExperimentSpecModel,
    TrainingSpec,
    build_demo_variants,
)
from research.literature_sources import (
    AcademicSources,
    ReferenceCandidate,
    VerificationResult,
)

#: Short methodological notes about each corpus entry (facts about the works).
METHOD_NOTES = {
    "schulman2017ppo": "Introduces PPO with a clipped surrogate objective for stable policy-gradient updates.",
    "mnih2015dqn": "Deep Q-Network trained with experience replay and a target network to play Atari from pixels.",
    "schulman2015gae": "Generalized Advantage Estimation trading bias against variance in policy-gradient advantage estimates.",
    "schulman2015trpo": "Trust Region Policy Optimization with a monotonic-improvement motivation for policy updates.",
    "mnih2013ataridqn": "Early deep RL work combining Q-learning with convolutional networks and experience replay.",
    "hessel2017rainbow": "Combines six DQN extensions into a single agent and ablates their contributions.",
    "sutton2018rlbook": "Standard textbook covering MDPs, policy gradients, value methods and exploration.",
}

GAP_TEMPLATES: list[dict[str, Any]] = [
    {
        "gap_id": "gap-noise-robustness",
        "description": "Robustness of learned policies versus baselines under increasing observation noise at equal interaction budgets.",
        "methodological_weakness": "Many small studies vary one factor at a time and omit equal-budget baselines.",
        "novelty": 0.55,
        "significance": 0.70,
        "feasibility": 0.90,
        "testability": 0.90,
        "resource_cost": 0.35,  # lower is cheaper
        "safety": 0.95,
    },
    {
        "gap_id": "gap-sparsity-noise-interaction",
        "description": "Interaction between reward sparsity and observation noise across algorithm families.",
        "methodological_weakness": "Sparsity and noise are usually studied in isolation.",
        "novelty": 0.60,
        "significance": 0.65,
        "feasibility": 0.85,
        "testability": 0.85,
        "resource_cost": 0.40,
        "safety": 0.95,
    },
    {
        "gap_id": "gap-sample-efficiency-complexity",
        "description": "Sample efficiency of PPO versus DQN as environment complexity grows on a fixed episode budget.",
        "methodological_weakness": "Sample-efficiency comparisons often use unequal tuning budgets.",
        "novelty": 0.45,
        "significance": 0.60,
        "feasibility": 0.90,
        "testability": 0.90,
        "resource_cost": 0.30,
        "safety": 0.95,
    },
]


def _score(candidate: dict[str, Any]) -> float:
    return round(
        0.20 * candidate["novelty"]
        + 0.20 * candidate["significance"]
        + 0.15 * candidate["feasibility"]
        + 0.20 * candidate["testability"]
        + 0.15 * (1.0 - candidate["resource_cost"])
        + 0.10 * candidate["safety"],
        4,
    )


class LiteratureReviewAgent(BaseAgent):
    agent_id = "LITERATURE"
    order = 2
    name = "Literature Review Agent"
    role = "Searches authorized academic sources, verifies citations and extracts methods and limitations."
    capabilities = ("literature_search", "citation_verification", "provenance")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "literature_review":
            raise ValueError(f"LITERATURE does not handle task type: {task.task_type}")
        state: dict[str, Any] = ctx.service("state")
        corpus_path = PROJECT_ROOT / "datasets" / "literature" / "rl_corpus.json"
        corpus = json.loads(Path(corpus_path).read_text(encoding="utf-8"))
        sources: AcademicSources | None = ctx.services.get("academic_sources")

        records: list[dict[str, Any]] = []
        for ref in corpus["references"]:
            candidate = ReferenceCandidate(
                key=ref["key"],
                title=ref["title"],
                authors=ref.get("authors", []),
                year=ref.get("year"),
                venue=ref.get("venue", ""),
                doi=ref.get("doi"),
                arxiv_id=ref.get("arxiv_id"),
                url=ref.get("url"),
            )
            if sources is None:
                verification = VerificationResult(False, "", "offline: verification service unavailable")
            else:
                verification = sources.verify(candidate)
            row = Citation(
                session_id=ctx.session_id,
                title=ref["title"],
                authors=ref.get("authors", []),
                venue=ref.get("venue", ""),
                year=ref.get("year"),
                doi=ref.get("doi"),
                url=ref.get("url"),
                source=ref.get("arxiv_id") and "arxiv" or (ref.get("doi") and "doi" or "corpus"),
                verified=verification.verified,
                metadata_={
                    "key": ref["key"],
                    "arxiv_id": ref.get("arxiv_id"),
                    "verification": {
                        "verified": verification.verified,
                        "provider": verification.provider,
                        "reason": verification.reason,
                        "metadata": verification.metadata,
                    },
                    "method_note": METHOD_NOTES.get(ref["key"], ""),
                },
            )
            ctx.db.add(row)
            ctx.db.flush()
            records.append(
                {
                    "citation_id": row.id,
                    "key": ref["key"],
                    "title": ref["title"],
                    "year": ref.get("year"),
                    "verified": verification.verified,
                    "provider": verification.provider,
                    "reason": verification.reason,
                    "method_note": METHOD_NOTES.get(ref["key"], ""),
                }
            )

        verified = [r for r in records if r["verified"]]
        unverified = [r for r in records if not r["verified"]]
        summary = {
            "corpus_size": len(records),
            "verified_count": len(verified),
            "unverified_count": len(unverified),
            "policy": "Only verified citations may appear in the report reference list.",
            "domain": corpus.get("domain"),
        }
        state["citations"] = records
        state["literature"] = summary
        artifact = ctx.artifacts.save_json(
            "literature",
            "literature_review.json",
            {"summary": summary, "citations": records},
            metadata={"agent": self.agent_id},
        )
        return AgentResult(
            summary=(
                f"Reviewed local corpus of {len(records)} references; "
                f"{len(verified)} verified online, {len(unverified)} unverified."
            ),
            payload={"summary": summary, "citations": records},
            output_refs=[ArtifactRef(kind="literature", ref=artifact.id, sha256=artifact.sha256)],
            uncertainty=self.uncertainty(
                UncertaintyLevel.MEDIUM,
                "Verification depends on network availability of academic APIs.",
                [
                    "Unverified references are excluded from report references.",
                    "Local corpus is small and domain-specific.",
                ],
            ),
            decision_summary="Proceed to gap discovery with verified and unverified references clearly separated.",
        )


class GapDiscoveryAgent(BaseAgent):
    agent_id = "GAP"
    order = 3
    name = "Research Gap Discovery Agent"
    role = "Identifies unanswered questions, methodological weaknesses and ranks opportunities."
    capabilities = ("gap_analysis", "opportunity_ranking")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "gap_discovery":
            raise ValueError(f"GAP does not handle task type: {task.task_type}")
        state: dict[str, Any] = ctx.service("state")
        candidates = []
        for template in GAP_TEMPLATES:
            candidate = dict(template)
            candidate["score"] = _score(candidate)
            candidate["label"] = "ESTIMATE"
            candidates.append(candidate)
        candidates.sort(key=lambda c: c["score"], reverse=True)
        for rank, candidate in enumerate(candidates, start=1):
            candidate["rank"] = rank

        payload = {
            "candidates": candidates,
            "disclaimer": (
                "Novelty scores are heuristic ESTIMATES, not proof that a discovery is "
                "original. Scores are not derived from a systematic literature search."
            ),
            "literature_context": state.get("literature", {}),
        }
        state["gaps"] = candidates
        artifact = ctx.artifacts.save_json(
            "gaps", "gap_discovery.json", payload, metadata={"agent": self.agent_id}
        )
        return AgentResult(
            summary=f"Ranked {len(candidates)} candidate research opportunities.",
            payload=payload,
            output_refs=[ArtifactRef(kind="gaps", ref=artifact.id, sha256=artifact.sha256)],
            uncertainty=self.uncertainty(
                UncertaintyLevel.HIGH,
                "Novelty and significance are subjective estimates without a systematic review.",
                ["Possible prior work not covered by the local corpus."],
            ),
            decision_summary=f"Top opportunity: {candidates[0]['gap_id']} (score {candidates[0]['score']}).",
        )


HYPOTHESIS_TEMPLATES: list[dict[str, Any]] = [
    {
        "key": "learned_vs_baseline_noise",
        "statement": (
            "Learned policies (PPO, DQN) achieve a higher mean evaluation success rate than "
            "the random baseline under observation noise >= 0.15 at an equal episode budget."
        ),
        "rationale": (
            "Noise-robustness of learned policies is a ranked gap; equal budgets make the "
            "comparison controlled."
        ),
        "question_index": 1,
        "iv": ["algorithm family", "observation_noise"],
        "dv": ["eval_success_rate", "eval_mean_reward"],
        "controls": ["episode budget", "evaluation seeds", "max steps", "layout per seed"],
        "null": "No difference in mean evaluation success rate between learned policies and random.",
        "alternative": "Learned policies have a higher mean evaluation success rate than random.",
        "expected": "PPO and DQN exceed random; the advantage may shrink as noise increases.",
        "falsification": (
            "Holm-adjusted p >= 0.05 for every learned-vs-random comparison, or a "
            "negative effect size (Cliff's delta <= 0)."
        ),
        "assumptions": [
            "A fixed layout per training seed is representative of the task family.",
            "Gaussian coordinate noise is a reasonable proxy for observation noise.",
        ],
    },
    {
        "key": "ppo_vs_dqn_sample_efficiency",
        "statement": (
            "PPO reaches the success-rate threshold in fewer training episodes than DQN "
            "at an equal episode budget."
        ),
        "rationale": "Ranked gap on sample efficiency with equal tuning budgets.",
        "question_index": 2,
        "iv": ["algorithm"],
        "dv": ["sample_efficiency_episode"],
        "controls": ["episode budget", "network size class", "evaluation protocol"],
        "null": "PPO and DQN require the same number of episodes to reach threshold.",
        "alternative": "PPO requires fewer episodes to reach the threshold than DQN.",
        "expected": "On-policy PPO may plateau faster; DQN may need more warmup.",
        "falsification": "DQN reaches threshold in fewer episodes (median) than PPO.",
        "assumptions": ["One hyperparameter setting per algorithm, not tuned per cell."],
    },
    {
        "key": "noise_degrades_heuristic_more",
        "statement": (
            "Observation noise degrades the heuristic baseline more than learned policies "
            "because the heuristic relies directly on noisy coordinates."
        ),
        "rationale": "Heuristic uses the noisy observation as if it were exact.",
        "question_index": 0,
        "iv": ["algorithm", "observation_noise"],
        "dv": ["eval_success_rate"],
        "controls": ["same evaluation seeds", "same noise levels"],
        "null": "Noise degradation is equal across algorithms.",
        "alternative": "Heuristic degradation exceeds that of learned policies.",
        "expected": "Heuristic drops sharply; learned policies degrade more gracefully.",
        "falsification": "Heuristic degradation is not larger than either learned policy's.",
        "assumptions": ["Degradation measured as success(noise=0) - success(noise=max)."],
    },
]


class HypothesisGenerationAgent(BaseAgent):
    agent_id = "HYPOTHESIS"
    order = 4
    name = "Hypothesis Generation Agent"
    role = "Generates structured, falsifiable hypotheses and rejects unassessable ones."
    capabilities = ("hypothesis_generation", "falsifiability_validation")

    REQUIRED_FIELDS = (
        "statement",
        "null_hypothesis",
        "alternative_hypothesis",
        "falsification_criteria",
        "dependent_variables",
    )

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "hypothesis_generation":
            raise ValueError(f"HYPOTHESIS does not handle task type: {task.task_type}")
        state: dict[str, Any] = ctx.service("state")
        questions = state.get("research_questions", [])
        accepted: list[dict[str, Any]] = []
        rejected: list[dict[str, Any]] = []

        for template in HYPOTHESIS_TEMPLATES:
            payload = {
                "key": template["key"],
                "statement": template["statement"],
                "rationale": template["rationale"],
                "supporting_evidence": [
                    f"research question: {questions[template['question_index']]['question'] if len(questions) > template['question_index'] else 'n/a'}",
                    "gap ranking (ESTIMATE, not prior-work proof)",
                ],
                "independent_variables": template["iv"],
                "dependent_variables": template["dv"],
                "control_variables": template["controls"],
                "null_hypothesis": template["null"],
                "alternative_hypothesis": template["alternative"],
                "expected_outcome": template["expected"],
                "falsification_criteria": template["falsification"],
                "known_assumptions": template["assumptions"],
                "uncertainty": {
                    "level": "medium",
                    "rationale": "Hypotheses derived from gaps with estimated novelty.",
                    "sources_of_risk": ["Small sample sizes", "Single environment family"],
                },
            }
            missing = [f for f in self.REQUIRED_FIELDS if not payload.get(f)]
            if missing:
                rejected.append({"key": template["key"], "reason": f"missing fields: {missing}"})
                continue
            row = Hypothesis(
                session_id=ctx.session_id,
                question_id=questions[template["question_index"]]["id"]
                if len(questions) > template["question_index"]
                else None,
                statement=template["statement"],
                rationale=template["rationale"],
                status="proposed",
                payload=payload,
                evidence_refs=[],
            )
            ctx.db.add(row)
            ctx.db.flush()
            payload["hypothesis_id"] = row.id
            payload["db_id"] = row.id
            accepted.append(payload)

        state["hypotheses"] = accepted
        state["hypotheses_rejected"] = rejected
        artifact = ctx.artifacts.save_json(
            "hypotheses",
            "hypotheses.json",
            {"accepted": accepted, "rejected": rejected},
            metadata={"agent": self.agent_id},
        )
        return AgentResult(
            summary=f"Generated {len(accepted)} falsifiable hypotheses ({len(rejected)} rejected).",
            payload={"accepted": accepted, "rejected": rejected},
            output_refs=[ArtifactRef(kind="hypotheses", ref=artifact.id, sha256=artifact.sha256)],
            uncertainty=self.uncertainty(
                UncertaintyLevel.MEDIUM,
                "Hypotheses are structured but not yet grounded in verified literature.",
                ["Expected outcomes may not hold"],
            ),
            decision_summary="Hypotheses are HYPOTHESIS-level claims until experiment evidence exists.",
        )


class ExperimentDesignAgent(BaseAgent):
    agent_id = "DESIGN"
    order = 5
    name = "Experiment Design Agent"
    role = "Converts approved hypotheses into pre-registered, executable experiment specifications."
    capabilities = ("experiment_design", "power_planning", "pre_registration")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "experiment_design":
            raise ValueError(f"DESIGN does not handle task type: {task.task_type}")
        state: dict[str, Any] = ctx.service("state")
        hypotheses = state.get("hypotheses", [])
        if not hypotheses:
            raise ValueError("no hypotheses available for experiment design")
        selected = hypotheses[0]
        row = ctx.db.get(Hypothesis, selected["db_id"])
        if row is not None:
            row.status = "approved"

        research = ctx.settings.research
        smoke = bool(ctx.services.get("smoke", False))
        seeds = research.smoke_seeds if smoke else research.demo_seeds
        episodes = research.smoke_episodes if smoke else research.demo_episodes
        variants = (
            build_demo_variants(complexities=(6,), noises=(0.0, 0.15), sparsities=("sparse",))
            if smoke
            else build_demo_variants()
        )
        spec = ExperimentSpecModel(
            name=f"rl-factorial-{'smoke' if smoke else 'main'}",
            research_question="How do RL algorithms perform under varying complexity and observation noise?",
            hypothesis_id=selected["db_id"],
            algorithms=["random", "heuristic", "ppo", "dqn"],
            env_variants=variants,
            seeds=seeds,
            training=TrainingSpec(episodes=episodes, eval_episodes=10 if smoke else 20),
            notes="Registered before execution to prevent selective reporting.",
        )
        spec_dict = spec.model_dump()
        spec_dict["spec_hash"] = spec_hash(spec_dict)
        run_count = spec.run_count()
        est_seconds_per_run = 2.5
        estimate = {
            "run_count": run_count,
            "estimated_runtime_s": round(run_count * est_seconds_per_run, 1),
            "estimated_runtime_note": "Heuristic estimate from laptop-scale CPU runs; actual runtime is measured.",
            "estimated_cost_usd": 0.0,
            "cost_note": "Local CPU execution only; model cost is tracked separately by the router.",
        }
        statistical_plan = {
            "primary_metric": "eval_success_rate",
            "secondary_metrics": ["eval_mean_reward", "sample_efficiency_episode"],
            "comparisons": "Each algorithm vs the random baseline, pooled across variants.",
            "multiplicity": "Holm-Bonferroni correction across algorithm comparisons.",
            "effect_sizes": ["Cohen's d", "Cliff's delta"],
            "per_cell": "Descriptive only (small n).",
            "replication": "The strongest supported claim is replicated with fresh seeds.",
            "stopping_condition": "Fixed pre-registered budget; no interim stopping or peeking.",
        }
        spec_row = ExperimentSpec(
            session_id=ctx.session_id,
            hypothesis_id=selected["db_id"],
            name=spec.name,
            spec=spec_dict,
            spec_hash=spec_dict["spec_hash"],
            status="registered",
        )
        ctx.db.add(spec_row)
        ctx.db.flush()

        state["spec"] = spec_dict
        state["spec_id"] = spec_row.id
        state["statistical_plan"] = statistical_plan
        state["selected_hypothesis"] = selected
        payload = {
            "spec": spec_dict,
            "spec_id": spec_row.id,
            "spec_hash": spec_dict["spec_hash"],
            "statistical_plan": statistical_plan,
            "cost_estimate": estimate,
        }
        artifact = ctx.artifacts.save_json(
            "design", "experiment_design.json", payload, metadata={"agent": self.agent_id}
        )
        return AgentResult(
            summary=f"Registered experiment spec {spec_row.id[:8]} with {run_count} planned runs.",
            payload=payload,
            output_refs=[ArtifactRef(kind="design", ref=artifact.id, sha256=artifact.sha256)],
            uncertainty=self.uncertainty(
                UncertaintyLevel.MEDIUM,
                "Pre-registered design with small per-cell samples.",
                ["Runtime estimate is heuristic", "Hyperparameters are not tuned per cell"],
            ),
            decision_summary="Spec is frozen; execution must follow it exactly.",
        )
