/** Shapes of the JSON documents stored in results / analysis artifacts. */

export interface DescribeStats {
  n: number;
  mean?: number;
  std?: number;
  median?: number;
  min?: number;
  max?: number;
}

export interface ComparisonDoc {
  treatment?: DescribeStats;
  control?: DescribeStats;
  welch_t?: { statistic?: number; p_value?: number | null };
  mann_whitney?: { statistic?: number; p_value?: number | null };
  cohens_d?: number;
  cliffs_delta?: number;
}

export interface AnalysisDoc {
  primary_metric?: string;
  n_runs_total?: number;
  n_completed?: number;
  n_failed?: number;
  cells?: Array<{
    algorithm: string;
    variant: string;
    n: number;
    success_rate?: DescribeStats;
    success_ci95?: [number, number];
  }>;
  pooled?: Record<string, DescribeStats>;
  comparisons_vs_random?: Record<string, ComparisonDoc>;
  holm_adjusted_p?: Record<string, number | null>;
  noise_degradation?: Record<
    string,
    { noise_low: number; noise_high: number; success_low: number; success_high: number; delta: number }
  >;
  complexity_effect?: Record<string, Record<string, number>>;
  learning_curves?: Record<string, Array<{ episode: number; success_rate: number }>>;
  claims?: Array<{
    id: string;
    statement: string;
    label?: string;
    supported?: boolean | null;
    statistics?: Record<string, unknown>;
  }>;
  limitations?: string[];
}

export interface RunDoc {
  algorithm: string;
  variant: string;
  seed: number;
  status: string;
  metrics?: Record<string, unknown>;
  wall_time_s?: number;
  peak_memory_mb?: number;
  failure_class?: string | null;
  error?: { type?: string; message?: string } | null;
}

export interface ResultsDoc {
  spec_name?: string;
  spec_hash?: string;
  summary?: {
    total?: number;
    completed?: number;
    failed?: number;
    runtime_s?: number;
    failure_classes?: string[];
  };
  runs?: RunDoc[];
  environment?: Record<string, unknown>;
  dependency_versions?: Record<string, string>;
  generated_at?: string;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function parseArtifactJson(content: string): unknown | null {
  try {
    return JSON.parse(content) as unknown;
  } catch {
    return null;
  }
}

export function isAnalysisDoc(value: unknown): value is AnalysisDoc {
  return isRecord(value) && ("pooled" in value || "claims" in value || "comparisons_vs_random" in value);
}

export function isResultsDoc(value: unknown): value is ResultsDoc {
  return isRecord(value) && ("runs" in value || "summary" in value || "spec_name" in value);
}

export function metricOf(run: RunDoc, name: string): number | null {
  const value = run.metrics?.[name];
  return typeof value === "number" && Number.isFinite(value) ? value : null;
}
