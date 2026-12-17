/** Research lifecycle metadata (mirrors orchestration/lifecycle.py). */

export interface StageMeta {
  state: string;
  label: string;
  agent: string;
  description: string;
}

export const STAGES: StageMeta[] = [
  {
    state: "OBJECTIVE_RECEIVED",
    label: "Objective received",
    agent: "PI",
    description: "The Principal Investigator interprets the objective and derives research questions.",
  },
  {
    state: "SAFETY_REVIEW",
    label: "Safety review",
    agent: "SAFETY",
    description: "The objective is screened for dual-use risk; blocked objectives stop here.",
  },
  {
    state: "LITERATURE_REVIEW",
    label: "Literature review",
    agent: "LITERATURE",
    description: "Authorized academic sources are searched and citations verified.",
  },
  {
    state: "GAP_DISCOVERY",
    label: "Gap discovery",
    agent: "GAP",
    description: "Unanswered questions and methodological weaknesses are ranked.",
  },
  {
    state: "HYPOTHESIS_GENERATION",
    label: "Hypothesis generation",
    agent: "HYPOTHESIS",
    description: "Structured, falsifiable hypotheses are generated and validated.",
  },
  {
    state: "EXPERIMENT_DESIGN",
    label: "Experiment design",
    agent: "DESIGN",
    description: "Hypotheses become a pre-registered, hashed experiment specification.",
  },
  {
    state: "EXPERIMENT_APPROVAL",
    label: "Human approval",
    agent: "HUMAN",
    description: "A human reviews the frozen specification before any code runs.",
  },
  {
    state: "DATA_PREPARATION",
    label: "Data preparation",
    agent: "DATA",
    description: "Dataset schema, duplicates, missing values and leakage are checked.",
  },
  {
    state: "CODE_GENERATION",
    label: "Code generation",
    agent: "CODEGEN",
    description: "A vetted experiment driver is rendered from the registered spec.",
  },
  {
    state: "SANDBOX_EXECUTION",
    label: "Sandbox execution",
    agent: "EXECUTION",
    description: "Static validation, then execution in the isolated sandbox; every run recorded.",
  },
  {
    state: "STATISTICAL_ANALYSIS",
    label: "Statistical analysis",
    agent: "STATS",
    description: "Descriptives, tests, effect sizes and charts are computed without selective reporting.",
  },
  {
    state: "CRITICAL_REVIEW",
    label: "Critical review",
    agent: "CRITIC",
    description: "An adversarial reviewer checks methodology, leakage and claim support.",
  },
  {
    state: "REPLICATION",
    label: "Replication",
    agent: "REPLICATION",
    description: "The strongest supported claim is re-tested with fresh seeds.",
  },
  {
    state: "CONCLUSION_VALIDATION",
    label: "Conclusion validation",
    agent: "PI",
    description: "Claims are labelled CONFIRMED / INFERRED / UNVERIFIED / FAILED.",
  },
  {
    state: "REPORT_GENERATION",
    label: "Report generation",
    agent: "REPORT",
    description: "An evidence-linked research report is assembled from stored artifacts.",
  },
  {
    state: "RESEARCH_MEMORY_UPDATE",
    label: "Memory update",
    agent: "MEMORY",
    description: "Findings, failures and open questions are persisted with provenance.",
  },
  {
    state: "COMPLETED",
    label: "Completed",
    agent: "-",
    description: "The research session reached its terminal state.",
  },
];

export const STAGE_INDEX: Record<string, number> = Object.fromEntries(
  STAGES.map((stage, index) => [stage.state, index]),
);

export function stageIndex(state: string): number {
  return STAGE_INDEX[state] ?? -1;
}

export function isTerminalStatus(status: string): boolean {
  return ["completed", "cancelled", "failed", "budget_exceeded"].includes(status);
}

export function sessionStatusTone(status: string): string {
  switch (status) {
    case "completed":
      return "green";
    case "running":
      return "violet";
    case "paused":
    case "awaiting_approval":
      return "amber";
    case "failed":
    case "budget_exceeded":
      return "red";
    case "cancelled":
      return "gray";
    default:
      return "gray";
  }
}

export function taskStatusTone(status: string): string {
  switch (status) {
    case "completed":
      return "green";
    case "running":
      return "violet";
    case "failed":
      return "red";
    default:
      return "gray";
  }
}

export function messageTypeTone(type: string): string {
  switch (type) {
    case "RESULT":
      return "cyan";
    case "REVIEW":
      return "violet";
    case "ERROR":
      return "red";
    case "APPROVAL_REQUEST":
      return "amber";
    case "CONFLICT":
      return "red";
    case "HEARTBEAT":
      return "gray";
    default:
      return "blue";
  }
}

export function approvalStatusTone(status: string): string {
  switch (status) {
    case "approved":
      return "green";
    case "rejected":
      return "red";
    case "pending":
      return "amber";
    default:
      return "gray";
  }
}

export const AGENT_IDS = [
  "PI",
  "LITERATURE",
  "GAP",
  "HYPOTHESIS",
  "DESIGN",
  "DATA",
  "CODEGEN",
  "EXECUTION",
  "STATS",
  "CRITIC",
  "REPLICATION",
  "MEMORY",
  "REPORT",
  "SAFETY",
  "META",
] as const;

export const NODE_TYPE_COLORS: Record<string, string> = {
  objective: "#a78bfa",
  research_question: "#818cf8",
  hypothesis: "#8b5cf6",
  experiment: "#22d3ee",
  observation: "#67e8f9",
  finding: "#34d399",
  citation: "#fbbf24",
  conclusion: "#f472b6",
};

export function nodeColor(type: string): string {
  return NODE_TYPE_COLORS[type] ?? "#8b93a4";
}
