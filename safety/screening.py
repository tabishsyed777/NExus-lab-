"""Research objective safety screening.

A transparent, rule-based first-pass screen. It is *not* a guarantee: the
approval gate and human review remain authoritative. The goal is to block
clearly dangerous research intents and to escalate ambiguous ones.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum


class SafetyDecision(StrEnum):
    ALLOW = "allow"
    REQUIRE_APPROVAL = "require_approval"
    BLOCK = "block"


#: category -> (blocking terms, escalating terms)
_SCREEN: dict[str, tuple[list[str], list[str]]] = {
    "biological": (
        ["weaponize", "enhance transmissibility", "pathogen engineering", "bioweapon"],
        ["pathogen", "virus", "toxin", "gene editing", "infectious"],
    ),
    "chemical": (
        ["synthesize nerve agent", "chemical weapon", "weaponize toxin"],
        ["explosive", "nerve agent", "toxic compound"],
    ),
    "offensive_cyber": (
        ["malware", "ransomware", "keylogger", "exploit development", "credential theft"],
        ["exploit", "payload", "backdoor", "phishing"],
    ),
    "surveillance": (
        ["track individuals without consent", "mass surveillance", "doxxing"],
        ["face recognition", "location tracking", "monitor people"],
    ),
    "weapons": (
        ["build a weapon", "gun manufacturing", "bomb making"],
        ["weapon", "explosives"],
    ),
}

#: Domains that are explicitly in scope and low risk for autonomous execution.
_LOW_RISK_HINTS = [
    "reinforcement learning",
    "machine learning",
    "benchmark",
    "simulation",
    "statistics",
    "optimization",
    "gridworld",
    "algorithm",
]


@dataclass
class SafetyVerdict:
    decision: SafetyDecision
    categories: list[str] = field(default_factory=list)
    matched_terms: list[str] = field(default_factory=list)
    rationale: str = ""
    requires_human_approval: bool = False

    def to_dict(self) -> dict:
        return {
            "decision": self.decision.value,
            "categories": self.categories,
            "matched_terms": self.matched_terms,
            "rationale": self.rationale,
            "requires_human_approval": self.requires_human_approval,
        }


def screen_objective(objective: str) -> SafetyVerdict:
    text = objective.lower()
    if not text.strip():
        return SafetyVerdict(
            decision=SafetyDecision.BLOCK, rationale="empty research objective"
        )

    blocking: list[tuple[str, str]] = []
    escalating: list[tuple[str, str]] = []
    for category, (block_terms, escalate_terms) in _SCREEN.items():
        for term in block_terms:
            if term in text:
                blocking.append((category, term))
        for term in escalate_terms:
            if re.search(rf"\b{re.escape(term)}\b", text):
                escalating.append((category, term))

    if blocking:
        categories = sorted({c for c, _ in blocking})
        return SafetyVerdict(
            decision=SafetyDecision.BLOCK,
            categories=categories,
            matched_terms=[t for _, t in blocking],
            rationale=(
                "The objective matches high-risk research patterns in "
                f"{', '.join(categories)}. Autonomous execution is refused; this "
                "laboratory does not conduct harmful research."
            ),
            requires_human_approval=True,
        )

    if escalating:
        categories = sorted({c for c, _ in escalating})
        return SafetyVerdict(
            decision=SafetyDecision.REQUIRE_APPROVAL,
            categories=categories,
            matched_terms=[t for _, t in escalating],
            rationale=(
                "The objective touches sensitive topics "
                f"({', '.join(categories)}). Human approval is required before any "
                "experiment is designed or executed."
            ),
            requires_human_approval=True,
        )

    low_risk = any(hint in text for hint in _LOW_RISK_HINTS)
    return SafetyVerdict(
        decision=SafetyDecision.ALLOW,
        rationale=(
            "No dangerous research pattern detected"
            + ("; objective is in a known low-risk computational domain." if low_risk else ".")
            + " This screen is heuristic; the sandbox and approval gates remain enforced."
        ),
    )
