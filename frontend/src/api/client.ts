/** Typed HTTP client for the NEXUS LAB API. */

import type {
  AgentInfo,
  AgentMessage,
  AgentTask,
  Approval,
  ApprovalDecisionBody,
  Artifact,
  ArtifactContent,
  Controls,
  EmergencyStopBody,
  GlobalStats,
  GraphData,
  Health,
  MemoryResponse,
  ModelStats,
  Project,
  ProjectCreateBody,
  RunBody,
  RunReport,
  Session,
  SessionCreateBody,
  SessionDetail,
  SettingsDump,
} from "./types";

const TOKEN_KEY = "nexus_api_token";

export function getToken(): string | null {
  try {
    return window.localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setToken(token: string | null): void {
  try {
    if (token) window.localStorage.setItem(TOKEN_KEY, token);
    else window.localStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable (private mode): keep the session tokenless */
  }
}

export const UNAUTHORIZED_EVENT = "nexus:unauthorized";

export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = "ApiError";
    this.status = status;
  }

  get isNetworkError(): boolean {
    return this.status === 0;
  }
}

async function parseErrorDetail(response: Response): Promise<string> {
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (typeof data.detail === "string") return data.detail;
    if (data.detail !== undefined) return JSON.stringify(data.detail);
  } catch {
    /* not JSON */
  }
  return `${response.status} ${response.statusText}`;
}

export type ArtifactContentResult =
  | { type: "text"; data: ArtifactContent }
  | { type: "binary"; blob: Blob };

export class ApiClient {
  constructor(private readonly baseUrl: string = "") {}

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    if (init.body !== undefined) headers.set("Content-Type", "application/json");
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);

    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}/api${path}`, { ...init, headers });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new ApiError(0, "Backend unreachable");
    }

    if (!response.ok) {
      if (response.status === 401) window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT));
      throw new ApiError(response.status, await parseErrorDetail(response));
    }
    if (response.status === 204) return undefined as T;
    const contentType = response.headers.get("content-type") ?? "";
    if (!contentType.includes("application/json")) return (await response.text()) as T;
    return (await response.json()) as T;
  }

  private get<T>(path: string, signal?: AbortSignal): Promise<T> {
    return this.request<T>(path, { signal });
  }

  private post<T>(path: string, body?: unknown): Promise<T> {
    return this.request<T>(path, {
      method: "POST",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  }

  /* system */
  health = (signal?: AbortSignal) => this.get<Health>("/health", signal);
  settings = (signal?: AbortSignal) => this.get<SettingsDump>("/settings", signal);
  agents = (signal?: AbortSignal) => this.get<AgentInfo[]>("/agents", signal);
  agent = (agentId: string, signal?: AbortSignal) =>
    this.get<AgentInfo>(`/agents/${encodeURIComponent(agentId)}`, signal);
  models = (signal?: AbortSignal) => this.get<ModelStats>("/models", signal);
  stats = (signal?: AbortSignal) => this.get<GlobalStats>("/stats", signal);

  /* projects */
  projects = (signal?: AbortSignal) => this.get<Project[]>("/projects", signal);
  project = (projectId: string, signal?: AbortSignal) =>
    this.get<Project>(`/projects/${projectId}`, signal);
  createProject = (body: ProjectCreateBody) => this.post<Project>("/projects", body);

  /* sessions */
  sessions = (projectId?: string, signal?: AbortSignal) =>
    this.get<Session[]>(
      `/sessions${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ""}`,
      signal,
    );
  session = (sessionId: string, signal?: AbortSignal) =>
    this.get<SessionDetail>(`/sessions/${sessionId}`, signal);
  createSession = (projectId: string, body: SessionCreateBody = {}) =>
    this.post<Session>(`/projects/${projectId}/sessions`, body);
  runSession = (sessionId: string, body: RunBody = {}) =>
    this.post<RunReport>(`/sessions/${sessionId}/run`, body);
  resumeSession = (sessionId: string, body: RunBody = {}) =>
    this.post<RunReport>(`/sessions/${sessionId}/resume`, body);
  pauseSession = (sessionId: string) => this.post<Session>(`/sessions/${sessionId}/pause`);
  cancelSession = (sessionId: string) => this.post<Session>(`/sessions/${sessionId}/cancel`);

  /* session sub-resources */
  tasks = (sessionId: string, signal?: AbortSignal) =>
    this.get<AgentTask[]>(`/sessions/${sessionId}/tasks`, signal);
  messages = (sessionId: string, signal?: AbortSignal) =>
    this.get<AgentMessage[]>(`/sessions/${sessionId}/messages`, signal);
  artifacts = (sessionId: string, signal?: AbortSignal) =>
    this.get<Artifact[]>(`/sessions/${sessionId}/artifacts`, signal);
  graph = (sessionId: string, signal?: AbortSignal) =>
    this.get<GraphData>(`/sessions/${sessionId}/graph`, signal);
  memory = (sessionId: string, query?: string, k = 8, signal?: AbortSignal) =>
    this.get<MemoryResponse>(
      `/sessions/${sessionId}/memory?${query ? `q=${encodeURIComponent(query)}&` : ""}k=${k}`,
      signal,
    );
  sessionApprovals = (sessionId: string, status?: string, signal?: AbortSignal) =>
    this.get<Approval[]>(
      `/sessions/${sessionId}/approvals${status ? `?status=${encodeURIComponent(status)}` : ""}`,
      signal,
    );

  /* approvals */
  approvals = (status?: string, sessionId?: string, signal?: AbortSignal) => {
    const params = new URLSearchParams();
    if (status) params.set("status", status);
    if (sessionId) params.set("session_id", sessionId);
    const query = params.toString();
    return this.get<Approval[]>(`/approvals${query ? `?${query}` : ""}`, signal);
  };
  decideApproval = (approvalId: string, body: ApprovalDecisionBody) =>
    this.post<Approval>(`/approvals/${approvalId}/decide`, body);

  /* artifacts */
  artifact = (artifactId: string, signal?: AbortSignal) =>
    this.get<Artifact>(`/artifacts/${artifactId}`, signal);
  artifactContent = async (
    artifactId: string,
    signal?: AbortSignal,
  ): Promise<ArtifactContentResult> => {
    const headers = new Headers();
    const token = getToken();
    if (token) headers.set("Authorization", `Bearer ${token}`);
    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}/api/artifacts/${artifactId}/content`, {
        headers,
        signal,
      });
    } catch (error) {
      if (error instanceof DOMException && error.name === "AbortError") throw error;
      throw new ApiError(0, "Backend unreachable");
    }
    if (!response.ok) {
      if (response.status === 401) window.dispatchEvent(new CustomEvent(UNAUTHORIZED_EVENT));
      throw new ApiError(response.status, await parseErrorDetail(response));
    }
    const contentType = response.headers.get("content-type") ?? "";
    if (contentType.includes("application/json")) {
      return { type: "text", data: (await response.json()) as ArtifactContent };
    }
    return { type: "binary", blob: await response.blob() };
  };

  /* controls */
  controls = (signal?: AbortSignal) => this.get<Controls>("/controls", signal);
  setEmergencyStop = (body: EmergencyStopBody) => this.post<Controls>("/controls/emergency-stop", body);
}

export const api = new ApiClient(import.meta.env.VITE_API_BASE_URL ?? "");
