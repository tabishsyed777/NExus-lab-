/** Types mirroring the NEXUS LAB API serializers (server/routes.py). */

export interface Health {
  status: string;
  app: string;
  version: string;
  environment: string;
  emergency_stop: boolean;
}

export interface AgentInfo {
  agent_id: string;
  name: string;
  role: string;
  capabilities: string[];
}

export interface ModelStats {
  mode: string;
  tokens_used: number;
  cost_used_usd: number;
  cache_entries: number;
  providers: string[];
}

export interface GlobalStats {
  projects: number;
  sessions: number;
  experiment_specs: number;
  experiment_runs: number;
  findings: number;
  artifacts: number;
  pending_approvals: number;
  emergency_stop: boolean;
}

export interface Project {
  id: string;
  name: string;
  objective: string;
  domain: string;
  status: string;
  config?: Record<string, unknown>;
  created_at?: string;
}

export interface Session {
  id: string;
  project_id: string;
  status: string;
  current_state: string;
  iteration: number;
  max_iterations: number;
  budget_limit_usd: number;
  budget_used_usd: number;
  time_limit_seconds: number;
  model_mode: string;
  started_at: string | null;
  finished_at: string | null;
  error: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface SessionDetail extends Session {
  checkpoint_keys: string[];
  lifecycle: string[];
}

export interface RunReport {
  session_id: string;
  status: string;
  current_state: string;
  steps: number;
  completed_states: string[];
  error: string | null;
  awaiting_approval_id: string | null;
  reason: string;
  session: Session;
}

export interface ArtifactRefJson {
  kind: string;
  ref: string;
  sha256?: string | null;
  description?: string;
}

export interface Uncertainty {
  level: string;
  rationale: string;
  sources_of_risk: string[];
}

export interface AgentTask {
  id: string;
  session_id: string;
  agent_id: string;
  task_type: string;
  state: string;
  status: string;
  attempts: number;
  result: {
    summary?: string;
    approved?: boolean;
    decision?: string;
    uncertainty?: Uncertainty;
  } | null;
  error: { type?: string; message?: string; traceback?: string } | null;
  duration_s: number | null;
  started_at: string | null;
  finished_at: string | null;
}

export interface AgentMessage {
  id: string;
  session_id: string;
  task_id: string | null;
  sender: string;
  recipient: string;
  message_type: string;
  objective: string;
  status: string;
  uncertainty: Uncertainty;
  output_refs: ArtifactRefJson[];
  evidence_refs: ArtifactRefJson[];
  error: Record<string, unknown> | null;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface Artifact {
  id: string;
  session_id: string | null;
  kind: string;
  path: string;
  sha256: string;
  size_bytes: number;
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface ArtifactContent {
  artifact_id: string;
  kind: string;
  sha256: string;
  content: string;
}

export interface GraphNode {
  id: string;
  node_type: string;
  ref_id: string;
  label: string;
  metadata: Record<string, unknown>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  metadata: Record<string, unknown>;
}

export interface GraphData {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

export interface MemoryRecord {
  id: string;
  category: string;
  content: string;
  verification_status: string;
  tags: string[];
  provenance: Record<string, unknown>;
  created_at: string;
}

export interface MemoryHit {
  record_id: string;
  category: string;
  content: string;
  score: number;
  verification_status: string;
  provenance: Record<string, unknown>;
}

export interface MemoryResponse {
  query: string | null;
  records?: MemoryRecord[];
  hits?: MemoryHit[];
}

export interface Approval {
  id: string;
  session_id: string | null;
  kind: string;
  title: string;
  payload: Record<string, unknown>;
  status: string;
  requested_by: string;
  decided_by: string | null;
  decision_note: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface Controls {
  emergency_stop: boolean;
}

/** The settings dump is free-form (nested pydantic model), so it stays open. */
export interface SettingsDump {
  app_name: string;
  environment: string;
  profile: string;
  database_url?: string;
  artifacts_dir?: string;
  api_host?: string;
  api_port?: number;
  rate_limit_per_minute?: number;
  sandbox?: Record<string, unknown>;
  models?: Record<string, unknown>;
  research?: Record<string, unknown>;
  [key: string]: unknown;
}

/* request bodies */
export interface ProjectCreateBody {
  name: string;
  objective: string;
  domain?: string;
}

export interface SessionCreateBody {
  max_iterations?: number;
  budget_limit_usd?: number;
  time_limit_seconds?: number;
  model_mode?: string;
}

export interface RunBody {
  smoke?: boolean;
  max_steps?: number | null;
}

export interface ApprovalDecisionBody {
  approve: boolean;
  decided_by?: string;
  note?: string;
}

export interface EmergencyStopBody {
  engaged: boolean;
  reason?: string;
}
