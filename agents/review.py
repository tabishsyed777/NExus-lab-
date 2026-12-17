"""Review agents: scientific critic, replication, research memory and report."""

from __future__ import annotations

from typing import Any

from agents.base import AgentContext, AgentResult, BaseAgent
from agents.protocol import ArtifactRef, TaskEnvelope, UncertaintyLevel
from database.models import Finding, KGNode, ReplicationRun
from experiments.codegen import generate_driver
from experiments.specs import ExperimentSpecModel
from knowledge_graph.graph import NodeType, Relation
from memory.store import MemoryCategory, VerificationStatus

REPORT_SECTIONS = [
    "Abstract",
    "Introduction",
    "Related Work",
    "Research Question",
    "Hypotheses",
    "Methodology",
    "Experimental Setup",
    "Results",
    "Statistical Analysis",
    "Discussion",
    "Limitations",
    "Replication Results",
    "Conclusion",
    "Future Work",
    "Verified References",
    "Reproducibility Appendix",
]


class ScientificCriticAgent(BaseAgent):
    agent_id = "CRITIC"
    order = 10
    name = "Scientific Critic Agent"
    role = "Independent adversarial reviewer; never automatically agrees with the PI."
    capabilities = ("methodological_review", "claim_checking", "leakage_detection")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "critical_review":
            raise ValueError(f"CRITIC does not handle task type: {task.task_type}")
        state: dict[str, Any] = ctx.service("state")
        analysis = state.get("analysis") or {}
        spec = state.get("spec") or {}
        issues: list[dict[str, Any]] = []

        def issue(severity: str, code: str, message: str, recommendation: str) -> None:
            issues.append(
                {
                    "severity": severity,
                    "code": code,
                    "message": message,
                    "recommendation": recommendation,
                }
            )

        cells = analysis.get("cells", [])
        if cells:
            smallest = min(c["n"] for c in cells)
            if smallest < 5:
                issue(
                    "medium",
                    "low_power",
                    f"Per-cell sample size is as low as n={smallest}; cell-level tests are underpowered.",
                    "Increase seeds per cell or restrict inference to pooled comparisons.",
                )
        if analysis.get("comparisons_vs_random") and not analysis.get("holm_adjusted_p"):
            issue("high", "no_multiplicity_control", "Multiple comparisons without correction.", "Apply Holm correction.")
        for claim in analysis.get("claims", []):
            stats = claim.get("statistics", {})
            adj = stats.get("holm_adjusted_p")
            if claim.get("supported") is True and adj is not None and adj >= 0.05:
                issue(
                    "high",
                    "unsupported_claim",
                    f"Claim {claim['id']} asserts support with Holm-adjusted p={adj}.",
                    "Downgrade the claim to UNVERIFIED.",
                )
        if analysis.get("n_failed", 0) > 0:
            issue(
                "low",
                "failed_runs_excluded",
                f"{analysis['n_failed']} failed run(s) were excluded from analysis (still stored as evidence).",
                "Account for failed runs in the report and their failure classes.",
            )
        if analysis.get("noise_degradation"):
            issue(
                "medium",
                "confounded_noise_estimate",
                "Noise degradation pools across reward-sparsity levels and seeds.",
                "Analyze noise within each sparsity level before drawing conclusions.",
            )
        dataset = state.get("dataset", {})
        if dataset.get("checks", {}).get("leakage_ok") is False:
            issue(
                "high",
                "data_leakage",
                "Training and evaluation seeds overlap.",
                "Fix the split before trusting any result.",
            )
        eval_episodes = int((spec.get("training") or {}).get("eval_episodes", 0))
        if eval_episodes and eval_episodes < 30:
            issue(
                "medium",
                "noisy_evaluation",
                f"Evaluation uses only {eval_episodes} episodes per run.",
                "Increase evaluation episodes for stable estimates.",
            )
        issue(
            "medium",
            "external_validity",
            "A single grid-navigation environment family with tiny MLPs was used.",
            "Do not generalize beyond this family without further experiments.",
        )
        issue(
            "low",
            "weak_baseline",
            "The heuristic baseline uses noisy goal coordinates, not an oracle planner.",
            "Add an oracle planner baseline in future work.",
        )
        issue(
            "low",
            "labeling",
            "Statistical claims are INFERRED until independent replication.",
            "Keep INFERRED labels in the report unless replication succeeds.",
        )

        supported = [c for c in analysis.get("claims", []) if c.get("supported") is True]
        high = [i for i in issues if i["severity"] == "high"]
        if high and any(i["code"] in ("data_leakage", "no_multiplicity_control") for i in high):
            verdict = "reject"
        elif high:
            verdict = "challenge"
        elif not supported:
            verdict = "needs_more_evidence"
        else:
            verdict = "approve_for_replication"

        payload = {
            "verdict": verdict,
            "issues": issues,
            "issue_counts": {
                s: sum(1 for i in issues if i["severity"] == s) for s in ("high", "medium", "low")
            },
            "supported_claims": [c["id"] for c in supported],
            "critic_independence": (
                "The critic evaluates claims against the stored analysis artifact and "
                "registered spec; it does not defer to the Principal Investigator."
            ),
        }
        state["critique"] = payload
        artifact = ctx.artifacts.save_json(
            "critique", "critical_review.json", payload, metadata={"agent": self.agent_id}
        )
        return AgentResult(
            summary=f"Critical review: {verdict} ({len(issues)} issue(s)).",
            payload=payload,
            output_refs=[ArtifactRef(kind="critique", ref=artifact.id, sha256=artifact.sha256)],
            approved=verdict != "reject",
            uncertainty=self.uncertainty(
                UncertaintyLevel.MEDIUM,
                "Mechanical checks over stored evidence; judgment calls are heuristic.",
            ),
            decision_summary=f"Verdict: {verdict}.",
        )


class ReplicationAgent(BaseAgent):
    agent_id = "REPLICATION"
    order = 11
    name = "Replication Agent"
    role = "Independently reproduces the strongest finding with fresh seeds."
    capabilities = ("replication", "robustness_checking")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "replication":
            raise ValueError(f"REPLICATION does not handle task type: {task.task_type}")
        state: dict[str, Any] = ctx.service("state")
        analysis = state.get("analysis") or {}

        if not ctx.settings.research.replication_enabled:
            payload = {
                "classification": "insufficient_evidence",
                "detail": {"reason": "replication disabled by configuration"},
            }
            state["replication"] = payload
            artifact = ctx.artifacts.save_json("replication", "replication.json", payload)
            return AgentResult(
                summary="Replication skipped: disabled by configuration.",
                payload=payload,
                output_refs=[ArtifactRef(kind="replication", ref=artifact.id, sha256=artifact.sha256)],
                approved=True,
                uncertainty=self.uncertainty(UncertaintyLevel.HIGH, "No replication performed."),
            )

        from experiments.replication import replicate

        spec_model = ExperimentSpecModel.model_validate(state["spec"])
        executor = ctx.service("executor")
        fresh_seeds = [101, 103, 107][: max(2, len(spec_model.seeds))]
        last: dict[str, Any] = {}

        def run_rep(rep_spec: dict[str, Any]) -> dict[str, Any]:
            source, digest = generate_driver(rep_spec)
            rep_spec = dict(rep_spec)
            rep_spec["spec_hash"] = digest
            outcome = executor.execute(rep_spec, source, purpose="replication")
            last.update(outcome.to_dict())
            if outcome.status != "completed" or outcome.results is None:
                raise RuntimeError(f"replication execution failed: {outcome.error}")
            return outcome.results

        rep = replicate(spec_model, analysis, fresh_seeds, run_rep)
        rep_analysis = rep.get("replication_analysis") or {}
        results = rep.get("replication_results") or {}
        summary = {
            "claim": rep.get("claim"),
            "classification": rep.get("classification"),
            "detail": rep.get("detail"),
            "replication_spec_name": (rep.get("replication_spec") or {}).get("name"),
            "replication_seeds": fresh_seeds,
            "n_completed": rep_analysis.get("n_completed"),
            "n_failed": rep_analysis.get("n_failed"),
            "comparisons": rep_analysis.get("comparisons_vs_random"),
            "holm_adjusted_p": rep_analysis.get("holm_adjusted_p"),
            "results_artifact_id": last.get("results_artifact_id"),
            "environment": results.get("environment"),
            "dependency_versions": results.get("dependency_versions"),
        }
        artifact = ctx.artifacts.save_json(
            "replication", "replication_summary.json", summary, metadata={"agent": self.agent_id}
        )

        row = ReplicationRun(
            session_id=ctx.session_id,
            original_run_ids=state.get("execution", {}).get("run_ids", []),
            replication_run_ids=[],
            classification=rep.get("classification", "insufficient_evidence"),
            payload={
                "claim": rep.get("claim"),
                "detail": rep.get("detail"),
                "artifact_id": artifact.id,
                "results_artifact_id": last.get("results_artifact_id"),
            },
        )
        ctx.db.add(row)
        ctx.db.flush()

        kg = ctx.knowledge_graph
        claim_id = (rep.get("claim") or {}).get("id")
        findings = (
            ctx.db.query(Finding)
            .filter(Finding.session_id == ctx.session_id)
            .all()
        )
        target_finding = next(
            (f for f in findings if (f.payload or {}).get("id") == claim_id), None
        )
        hypothesis = state.get("selected_hypothesis") or {}
        hyp_node = ctx.db.query(KGNode).filter(
            KGNode.session_id == ctx.session_id,
            KGNode.node_type == NodeType.HYPOTHESIS.value,
            KGNode.ref_id == hypothesis.get("db_id", ""),
        ).first()
        finding_node = None
        if target_finding is not None:
            finding_node = ctx.db.query(KGNode).filter(
                KGNode.session_id == ctx.session_id,
                KGNode.node_type == NodeType.FINDING.value,
                KGNode.ref_id == target_finding.id,
            ).first()
        if hyp_node and finding_node:
            relation = (
                Relation.REPLICATES
                if rep.get("classification") == "successfully_replicated"
                else Relation.FAILED_TO_REPLICATE
                if rep.get("classification") == "not_replicated"
                else Relation.REQUIRES_VERIFICATION
            )
            kg.link(hyp_node, finding_node, relation, session_id=ctx.session_id)

        state["replication"] = summary
        return AgentResult(
            summary=f"Replication: {summary['classification']}.",
            payload=summary,
            output_refs=[ArtifactRef(kind="replication", ref=artifact.id, sha256=artifact.sha256)],
            approved=True,
            uncertainty=self.uncertainty(
                UncertaintyLevel.MEDIUM,
                "Replication uses fresh seeds but the same environment family and code.",
                ["Same implementation may replicate bugs, not just findings"],
            ),
            decision_summary=f"Classification: {summary['classification']}.",
        )


class ResearchMemoryAgent(BaseAgent):
    agent_id = "MEMORY"
    order = 12
    name = "Research Memory Agent"
    role = "Maintains persistent memory; prevents unverified statements from becoming established knowledge."
    capabilities = ("memory_management", "provenance", "verification_policy")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "memory_update":
            raise ValueError(f"MEMORY does not handle task type: {task.task_type}")
        state: dict[str, Any] = ctx.service("state")
        memory = ctx.memory
        replication = state.get("replication") or {}
        classification = replication.get("classification")

        finding_ids = state.get("finding_ids", [])
        findings: list[Finding] = []
        for fid in finding_ids:
            finding_row = ctx.db.get(Finding, fid)
            if finding_row is not None:
                findings.append(finding_row)
        recorded: list[dict[str, Any]] = []
        for finding in findings:
            record = memory.record(
                MemoryCategory.LONG_TERM_RESEARCH,
                finding.statement,
                provenance={
                    "finding_id": finding.id,
                    "session_id": ctx.session_id,
                    "evidence_refs": finding.evidence_refs,
                    "initial_status": finding.status,
                },
                tags=["claim", finding.status.lower()],
            )
            outcome = "recorded_unverified"
            try:
                if classification == "successfully_replicated" and finding.status == "INFERRED":
                    memory.promote(
                        record.id,
                        VerificationStatus.SUPPORTED,
                        evidence_refs=finding.evidence_refs,
                        reason="claim supported by statistical analysis",
                    )
                    memory.promote(
                        record.id,
                        VerificationStatus.CONFIRMED,
                        evidence_refs=list(finding.evidence_refs)
                        + [{"kind": "replication", "ref": replication.get("results_artifact_id")}],
                        reason="successfully replicated with fresh seeds",
                    )
                    finding.status = "CONFIRMED"
                    outcome = "promoted_to_confirmed"
                elif classification == "not_replicated" and finding.status == "INFERRED":
                    memory.promote(
                        record.id,
                        VerificationStatus.REFUTED,
                        evidence_refs=[{"kind": "replication", "ref": replication.get("results_artifact_id")}],
                        reason="failed replication",
                    )
                    finding.status = "FAILED"
                    outcome = "refuted"
                elif classification == "partially_replicated" and finding.status == "INFERRED":
                    memory.promote(
                        record.id,
                        VerificationStatus.SUPPORTED,
                        evidence_refs=finding.evidence_refs,
                        reason="partially replicated",
                    )
                    outcome = "supported_partial"
            except ValueError as exc:  # promotion policy violation
                outcome = f"promotion_blocked: {exc}"
            recorded.append(
                {"finding_id": finding.id, "memory_id": record.id, "outcome": outcome,
                 "verification": record.verification_status}
            )

        # failed experiments are preserved
        failed_notes = []
        for run_id in state.get("execution", {}).get("run_ids", []):
            from database.models import ExperimentRun

            run = ctx.db.get(ExperimentRun, run_id)
            if run is not None and run.status != "completed":
                rec = memory.record(
                    MemoryCategory.FAILED_EXPERIMENT,
                    f"Failed experiment run: algorithm={run.algorithm} seed={run.seed} "
                    f"failure_class={run.failure_class}",
                    provenance={"run_id": run.id, "error": run.error, "session_id": ctx.session_id},
                    tags=["failure"],
                )
                failed_notes.append({"run_id": run.id, "memory_id": rec.id})

        open_questions = [
            claim["statement"]
            for claim in (state.get("analysis") or {}).get("claims", [])
            if claim.get("supported") is not True
        ]
        for question in open_questions:
            memory.record(
                MemoryCategory.LONG_TERM_RESEARCH,
                f"Open question (unresolved): {question}",
                provenance={"session_id": ctx.session_id, "source": "analysis"},
                tags=["open_question"],
            )

        payload = {
            "findings_recorded": recorded,
            "failed_experiments_recorded": failed_notes,
            "open_questions": len(open_questions),
            "policy": "CONFIRMED requires evidence references; unverified statements stay UNVERIFIED.",
        }
        artifact = ctx.artifacts.save_json(
            "memory", "memory_update.json", payload, metadata={"agent": self.agent_id}
        )
        state["memory_update"] = payload
        return AgentResult(
            summary=(
                f"Stored {len(recorded)} finding(s), {len(failed_notes)} failure(s) and "
                f"{len(open_questions)} open question(s) in research memory."
            ),
            payload=payload,
            output_refs=[ArtifactRef(kind="memory", ref=artifact.id, sha256=artifact.sha256)],
            uncertainty=self.uncertainty(
                UncertaintyLevel.LOW, "Promotion policy is explicitly enforced."
            ),
            decision_summary="Memory updated with provenance and verification status.",
        )


class ScientificReportAgent(BaseAgent):
    agent_id = "REPORT"
    order = 13
    name = "Scientific Report Agent"
    role = "Generates structured, evidence-linked research reports."
    capabilities = ("report_generation", "evidence_linking")

    def execute(self, task: TaskEnvelope, ctx: AgentContext) -> AgentResult:
        if task.task_type != "report_generation":
            raise ValueError(f"REPORT does not handle task type: {task.task_type}")
        state: dict[str, Any] = ctx.service("state")
        spec = state["spec"]
        analysis = state.get("analysis") or {}
        replication = state.get("replication") or {}
        conclusions = state.get("conclusions") or {}
        citations = state.get("citations") or []
        execution = state.get("execution") or {}
        dataset = state.get("dataset") or {}
        critique = state.get("critique") or {}

        results_artifact_id = execution.get("results_artifact_id", "")
        environment: dict[str, Any] = {}
        deps: dict[str, Any] = {}
        if results_artifact_id:
            try:
                results = ctx.artifacts.read_json(results_artifact_id)
                environment = results.get("environment", {})
                deps = results.get("dependency_versions", {})
            except Exception:
                pass

        verified = [c for c in citations if c.get("verified")]
        unverified_count = len(citations) - len(verified)
        pooled = analysis.get("pooled", {})
        comparisons = analysis.get("comparisons_vs_random", {})
        holm = analysis.get("holm_adjusted_p", {})
        claims = analysis.get("claims", [])
        labels = conclusions.get("claim_labels", {})

        def evidence_tag(claim_id: str) -> str:
            label = labels.get(claim_id, "UNVERIFIED")
            return (
                f"label: **{label}** | evidence: analysis artifact "
                f"`{str(state.get('analysis_artifact_id', ''))[:8]}`, results artifact "
                f"`{results_artifact_id[:8]}`, replication `{str(replication.get('results_artifact_id'))[:8]}`"
            )

        lines: list[str] = []
        add = lines.append

        add(f"# NEXUS LAB Research Report: {spec['name']}")
        add("")
        add(f"*Generated by the NEXUS LAB autonomous research pipeline. Session `{ctx.session_id}`.*")
        add("")

        add("## Abstract")
        add("")
        supported = [c for c in claims if c.get("supported") is True]
        add(
            f"This report presents a pre-registered computational experiment on the question: "
            f"\"{spec.get('research_question', '')}\". {analysis.get('n_completed', 0)} of "
            f"{analysis.get('n_runs_total', 0)} planned runs completed successfully; "
            f"{len(supported)} of {len(claims)} derived claim(s) reached statistical support. "
            f"Replication outcome: **{replication.get('classification', 'not run')}**. "
            "All numbers were produced by executed code in the sandbox; no results were simulated."
        )
        add("")

        add("## Introduction")
        add("")
        add(
            "The objective of this study was to quantify how reinforcement learning algorithms "
            "behave as environment complexity and observation noise increase, using equal "
            "interaction budgets and independent random seeds."
        )
        add("")

        add("## Related Work")
        add("")
        if verified:
            for c in verified:
                add(f"- {c['title']} ({c.get('year') or 'n.d.'}) - verified via {c.get('provider') or 'source'}.")
        else:
            add("No external references could be verified online in this run, so none are cited. "
                "Unverified corpus entries are excluded rather than presented as sources.")
        add("")

        add("## Research Question")
        add("")
        add(f"> {spec.get('research_question', '')}")
        add("")

        add("## Hypotheses")
        add("")
        for h in state.get("hypotheses", []):
            add(f"- **{h.get('key', h.get('hypothesis_id', '')[:8])}**: {h['statement']}")
            add(f"  - Null: {h['null_hypothesis']}")
            add(f"  - Alternative: {h['alternative_hypothesis']}")
            add(f"  - Falsification: {h['falsification_criteria']}")
        add("")

        add("## Methodology")
        add("")
        add(
            "A factorially designed experiment crossed algorithm (random, heuristic, PPO, DQN) "
            "with environment complexity, observation noise and reward sparsity. "
            "Every algorithm received the same number of training episodes and identical "
            "evaluation seeds. Hyperparameters were fixed in advance and not tuned per cell."
        )
        add("")

        add("## Experimental Setup")
        add("")
        add("| item | value |")
        add("|---|---|")
        add(f"| spec hash | `{spec.get('spec_hash', '')}` |")
        add(f"| seeds | {spec.get('seeds')} |")
        add(f"| training episodes | {spec.get('training', {}).get('episodes')} |")
        add(f"| evaluation episodes | {spec.get('training', {}).get('eval_episodes')} |")
        add(f"| variants | {len(spec.get('env_variants', []))} |")
        add(f"| algorithms | {', '.join(spec.get('algorithms', []))} |")
        add(f"| dataset sha256 | `{dataset.get('sha256', 'n/a')}` |")
        add(f"| sandbox backend | {execution.get('sandbox', {}).get('backend')} |")
        add("")

        add("## Results")
        add("")
        add("### Pooled success rate by algorithm")
        add("")
        add("| algorithm | n | mean | std | 95% CI (bootstrap) |")
        add("|---|---|---|---|---|")
        for algorithm in sorted(pooled):
            cell = next((c for c in analysis.get("cells", []) if c["algorithm"] == algorithm), None)
            ci = cell["success_ci95"] if cell else ("", "")
            add(
                f"| {algorithm} | {pooled[algorithm].get('n')} | {pooled[algorithm].get('mean')} "
                f"| {pooled[algorithm].get('std')} | {ci} |"
            )
        add("")
        add(
            "*Per-cell results (algorithm x variant) are stored in the analysis artifact; "
            "they are descriptive because of small per-cell samples.*"
        )
        add("")

        add("## Statistical Analysis")
        add("")
        add("Each algorithm was compared with the random baseline using Mann-Whitney U and "
            "Welch t-tests on pooled success rates; p-values were Holm-corrected.")
        add("")
        add("| algorithm | p (MWU) | Holm-adjusted p | Cohen's d | Cliff's delta |")
        add("|---|---|---|---|---|")
        for algorithm, comp in sorted(comparisons.items()):
            add(
                f"| {algorithm} | {comp['mann_whitney'].get('p_value')} | {holm.get(algorithm)} "
                f"| {comp['cohens_d']} | {comp['cliffs_delta']} |"
            )
        add("")
        add("### Derived claims")
        add("")
        for claim in claims:
            add(f"- **{claim['id']}** ({claim.get('label', 'UNVERIFIED')}): {claim['statement']}")
            add(f"  - {evidence_tag(claim['id'])}")
        add("")
        add("Correlation is not causation: the design manipulates algorithm and environment "
            "factors, but conclusions are limited to the measured conditions.")
        add("")

        add("## Discussion")
        add("")
        if supported:
            add("The evidence supports the following statements, subject to the limitations below:")
            for claim in supported:
                add(f"- {claim['statement']} ({labels.get(claim['id'], 'UNVERIFIED')})")
        else:
            add("No claim reached statistical support. The null results are retained and reported; "
                "they are not replaced by more favorable simulation output.")
        add("")

        add("## Limitations")
        add("")
        for limitation in analysis.get("limitations", []):
            add(f"- {limitation}")
        for issue in critique.get("issues", []):
            add(f"- [{issue['severity']}] {issue['message']} ({issue['recommendation']})")
        add("")

        add("## Replication Results")
        add("")
        add(f"- Classification: **{replication.get('classification', 'not run')}**")
        detail = replication.get("detail") or {}
        if detail:
            add(f"- Original effect (Cliff's delta): {detail.get('original_cliffs_delta')}")
            add(f"- Replication effect (Cliff's delta): {detail.get('replication_cliffs_delta')}")
            add(f"- Reason: {detail.get('reason', 'n/a')}")
        add(f"- Fresh seeds: {replication.get('replication_seeds')}")
        add(f"- Replication results artifact: `{str(replication.get('results_artifact_id'))[:8]}`")
        add("")

        add("## Conclusion")
        add("")
        confirmed = [c for c in claims if labels.get(c["id"]) == "CONFIRMED"]
        if confirmed:
            for claim in confirmed:
                add(f"- CONFIRMED: {claim['statement']}")
        elif supported:
            for claim in supported:
                add(f"- INFERRED (not yet replicated): {claim['statement']}")
        else:
            add("INSUFFICIENT EVIDENCE: no claim was statistically supported, so no scientific "
                "conclusion is asserted.")
        add("")

        add("## Future Work")
        add("")
        add("- Increase seeds per cell (n >= 10) and evaluation episodes (>= 30).")
        add("- Add an oracle planner baseline and continuous-control environments.")
        add("- Analyze noise within each reward-sparsity level to remove confounding.")
        add("- Tune hyperparameters per algorithm under an equal tuning budget.")
        add("")

        add("## Verified References")
        add("")
        if verified:
            for c in verified:
                authors = ", ".join(c.get("authors", [])[:5]) or "unknown authors"
                add(f"- {authors} ({c.get('year') or 'n.d.'}). {c['title']}. "
                    f"{c.get('venue', '')}. {c.get('url') or c.get('doi') or ''}")
        else:
            add("None verified in this run.")
        add("")
        add(f"Excluded unverified references: {unverified_count} (metadata could not be verified online).")
        add("")

        add("## Reproducibility Appendix")
        add("")
        add("```")
        add(f"session_id: {ctx.session_id}")
        add(f"spec_hash: {spec.get('spec_hash')}")
        add(f"driver_source_hash: {state.get('codegen', {}).get('source_hash')}")
        add(f"dataset_sha256: {dataset.get('sha256')}")
        add(f"training_seeds: {spec.get('seeds')}")
        add("eval_seed_base: 10000")
        add(f"python: {environment.get('python')}")
        add(f"platform: {environment.get('platform')}")
        add(f"dependencies: {deps}")
        add(f"sandbox: {execution.get('sandbox')}")
        add("```")
        add("")
        add("Artifact manifest:")
        add("")
        add("| kind | artifact id | sha256 |")
        add("|---|---|---|")
        for item in ctx.artifacts.manifest():
            add(f"| {item['kind']} | `{item['id'][:12]}` | `{item['sha256'][:16]}` |")
        add("")

        markdown = "\n".join(lines)
        artifact = ctx.artifacts.save_text(
            "report", "research_report.md", markdown, metadata={"agent": self.agent_id}
        )
        kg = ctx.knowledge_graph
        conclusion_node = kg.add_node(
            NodeType.CONCLUSION,
            f"Report {artifact.id[:8]}: {len(confirmed)} confirmed, {len(supported)} inferred claim(s)",
            session_id=ctx.session_id,
            ref_id=artifact.id,
        )
        hypothesis = state.get("selected_hypothesis") or {}
        hyp_node = ctx.db.query(KGNode).filter(
            KGNode.session_id == ctx.session_id,
            KGNode.node_type == NodeType.HYPOTHESIS.value,
            KGNode.ref_id == hypothesis.get("db_id", ""),
        ).first()
        if hyp_node:
            kg.link(hyp_node, conclusion_node, Relation.DERIVED_FROM, session_id=ctx.session_id)

        state["report"] = {"artifact_id": artifact.id, "path": artifact.path}
        return AgentResult(
            summary="Generated the evidence-linked research report.",
            payload={
                "sections": REPORT_SECTIONS,
                "artifact_id": artifact.id,
                "path": artifact.path,
                "claims_confirmed": len(confirmed),
                "claims_inferred": len(supported),
            },
            output_refs=[ArtifactRef(kind="report", ref=artifact.id, sha256=artifact.sha256)],
            uncertainty=self.uncertainty(
                UncertaintyLevel.MEDIUM,
                "Report content is generated mechanically from stored evidence; no external facts are asserted.",
                ["Small samples", "Single environment family"],
            ),
            decision_summary="Report links every experimental claim to its evidence artifacts.",
        )
