/** Experiment results and statistical analysis, rendered from stored artifacts. */

import { useMemo, useState } from "react";

import { api } from "../../api/client";
import type { Artifact } from "../../api/types";
import { BarChart, CHART_COLORS, GroupedBarChart, LineChart } from "../../components/Charts";
import { JsonView } from "../../components/JsonView";
import { Pill } from "../../components/Pill";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { IconActivity, IconFile } from "../../components/icons";
import {
  isAnalysisDoc,
  isResultsDoc,
  metricOf,
  parseArtifactJson,
  type AnalysisDoc,
  type ResultsDoc,
} from "../../features/results";
import { useResource } from "../../hooks/useResource";
import { formatDateTime, shortId } from "../../utils/format";

function StatTile({ label, value, foot }: { label: string; value: string; foot?: string }) {
  return (
    <div className="stat-card">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {foot && <div className="stat-foot">{foot}</div>}
    </div>
  );
}

function AnalysisView({ doc }: { doc: AnalysisDoc }) {
  const pooled = Object.entries(doc.pooled ?? {});
  const barData = pooled.map(([name, stats]) => ({
    label: name,
    value: stats.mean ?? 0,
    error: stats.std ?? 0,
  }));
  const curves = Object.entries(doc.learning_curves ?? {}).map(([name, points], index) => ({
    name,
    color: CHART_COLORS[index % CHART_COLORS.length],
    points: points.map((point) => ({ x: point.episode, y: point.success_rate })),
  }));
  const noise = Object.entries(doc.noise_degradation ?? {});
  const comparisons = Object.entries(doc.comparisons_vs_random ?? {});
  const claims = doc.claims ?? [];
  const supported = claims.filter((claim) => claim.supported === true).length;

  return (
    <div className="stack">
      <div className="grid grid-4">
        <StatTile label="Runs analyzed" value={String(doc.n_completed ?? "n/a")} foot={`${doc.n_failed ?? 0} failed · ${doc.n_runs_total ?? "?"} total`} />
        <StatTile label="Algorithms pooled" value={String(pooled.length)} foot={doc.primary_metric ?? "primary metric"} />
        <StatTile label="Claims supported" value={`${supported} / ${claims.length}`} foot="statistically supported" />
        <StatTile label="Cells" value={String(doc.cells?.length ?? 0)} foot="algorithm × variant" />
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Pooled success rate</span>
            <span className="card-subtitle">mean ± sd, evaluation episodes</span>
          </div>
          <div className="card-body">
            <BarChart data={barData} showError max={1} formatValue={(value) => value.toFixed(2)} />
          </div>
        </div>

        <div className="card">
          <div className="card-header">
            <span className="card-title">Learning curves</span>
            <span className="card-subtitle">rolling training success</span>
          </div>
          <div className="card-body">
            {curves.length > 0 ? (
              <LineChart
                series={curves}
                xLabel="episode"
                yLabel="success rate"
                yMax={1}
                formatY={(value) => value.toFixed(2)}
              />
            ) : (
              <div className="chart-empty">no learning curves stored</div>
            )}
          </div>
        </div>

        {noise.length > 0 && (
          <div className="card">
            <div className="card-header">
              <span className="card-title">Observation-noise effect</span>
              <span className="card-subtitle">success rate, lowest vs highest noise</span>
            </div>
            <div className="card-body">
              <GroupedBarChart
                groups={noise.map(([algorithm, entry]) => `${algorithm} (${entry.noise_low}→${entry.noise_high})`)}
                series={[
                  { name: "noise low", values: noise.map(([, entry]) => entry.success_low), color: CHART_COLORS[2] },
                  { name: "noise high", values: noise.map(([, entry]) => entry.success_high), color: CHART_COLORS[6] },
                ]}
                formatValue={(value) => value.toFixed(2)}
              />
            </div>
          </div>
        )}

        <div className="card">
          <div className="card-header">
            <span className="card-title">Comparisons vs random baseline</span>
          </div>
          <div className="card-body tight">
            {comparisons.length === 0 ? (
              <div className="chart-empty">no comparisons available</div>
            ) : (
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Algorithm</th>
                      <th className="num">n</th>
                      <th className="num">Mann-Whitney p</th>
                      <th className="num">Holm p</th>
                      <th className="num">Cohen&apos;s d</th>
                      <th className="num">Cliff&apos;s δ</th>
                    </tr>
                  </thead>
                  <tbody>
                    {comparisons.map(([algorithm, comparison]) => (
                      <tr key={algorithm}>
                        <td className="strong">{algorithm}</td>
                        <td className="num">{comparison.treatment?.n ?? "n/a"}</td>
                        <td className="num mono">{comparison.mann_whitney?.p_value?.toFixed(4) ?? "n/a"}</td>
                        <td className="num mono">{doc.holm_adjusted_p?.[algorithm]?.toFixed(4) ?? "n/a"}</td>
                        <td className="num mono">{comparison.cohens_d?.toFixed(3) ?? "n/a"}</td>
                        <td className="num mono">{comparison.cliffs_delta?.toFixed(3) ?? "n/a"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-header">
          <span className="card-title">Machine-derived claims</span>
          <span className="card-subtitle">no claim is asserted beyond its statistics</span>
        </div>
        <div className="card-body stack">
          {claims.length === 0 && <div className="small muted">No claims were derived.</div>}
          {claims.map((claim) => (
            <div key={claim.id} className="memory-hit">
              <div className="row wrap" style={{ gap: 8 }}>
                <Pill
                  tone={
                    claim.label === "INFERRED"
                      ? "violet"
                      : claim.label === "UNVERIFIED"
                        ? "gray"
                        : claim.supported === false
                          ? "red"
                          : "green"
                  }
                >
                  {claim.label ?? (claim.supported === true ? "INFERRED" : "UNVERIFIED")}
                </Pill>
                <span className="mono tiny faint">{claim.id}</span>
              </div>
              <div className="small">{claim.statement}</div>
              {claim.statistics && Object.keys(claim.statistics).length > 0 && (
                <details>
                  <summary className="tiny faint" style={{ cursor: "pointer" }}>
                    statistics
                  </summary>
                  <div className="mt-2">
                    <JsonView value={claim.statistics} />
                  </div>
                </details>
              )}
            </div>
          ))}
        </div>
      </div>

      {doc.limitations && doc.limitations.length > 0 && (
        <div className="card">
          <div className="card-header">
            <span className="card-title">Limitations</span>
          </div>
          <div className="card-body">
            <ul className="stack small muted" style={{ margin: 0, paddingLeft: 18 }}>
              {doc.limitations.map((limitation) => (
                <li key={limitation}>{limitation}</li>
              ))}
            </ul>
          </div>
        </div>
      )}
    </div>
  );
}

function ResultsView({ doc }: { doc: ResultsDoc }) {
  const runs = doc.runs ?? [];
  const completed = runs.filter((run) => run.status === "completed").length;
  const failed = runs.length - completed;
  return (
    <div className="stack">
      <div className="grid grid-4">
        <StatTile label="Runs" value={String(doc.summary?.total ?? runs.length)} foot={doc.spec_name ?? ""} />
        <StatTile label="Completed" value={String(doc.summary?.completed ?? completed)} foot="usable evidence" />
        <StatTile label="Failed" value={String(doc.summary?.failed ?? failed)} foot={(doc.summary?.failure_classes ?? []).join(", ") || "no failure classes"} />
        <StatTile label="Runtime" value={doc.summary?.runtime_s !== undefined ? `${doc.summary.runtime_s}s` : "n/a"} foot="measured in sandbox" />
      </div>

      <div className="card">
        <div className="card-header">
          <span className="card-title">Runs</span>
          <div className="card-actions">
            <Pill tone="gray">{runs.length} recorded</Pill>
          </div>
        </div>
        <div className="card-body tight">
          {runs.length === 0 ? (
            <div className="chart-empty">no runs in this document</div>
          ) : (
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Algorithm</th>
                    <th>Variant</th>
                    <th className="num">Seed</th>
                    <th>Status</th>
                    <th className="num">Eval success</th>
                    <th className="num">Eval reward</th>
                    <th className="num">Wall time</th>
                  </tr>
                </thead>
                <tbody>
                  {runs.map((run, index) => (
                    <tr key={`${run.algorithm}-${run.variant}-${run.seed}-${index}`}>
                      <td className="strong">{run.algorithm}</td>
                      <td className="muted">{run.variant}</td>
                      <td className="num mono">{run.seed}</td>
                      <td>
                        <Pill tone={run.status === "completed" ? "green" : "red"} dot>
                          {run.status}
                        </Pill>
                        {run.failure_class && (
                          <span className="tiny faint"> {run.failure_class}</span>
                        )}
                      </td>
                      <td className="num mono">
                        {metricOf(run, "eval_success_rate")?.toFixed(3) ?? "n/a"}
                      </td>
                      <td className="num mono">
                        {metricOf(run, "eval_mean_reward")?.toFixed(3) ?? "n/a"}
                      </td>
                      <td className="num mono">{run.wall_time_s?.toFixed(2) ?? "n/a"}s</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      <div className="grid grid-2">
        <div className="card">
          <div className="card-header">
            <span className="card-title">Environment</span>
          </div>
          <div className="card-body">
            <JsonView value={doc.environment ?? {}} />
          </div>
        </div>
        <div className="card">
          <div className="card-header">
            <span className="card-title">Dependency versions</span>
          </div>
          <div className="card-body">
            <JsonView value={doc.dependency_versions ?? {}} />
          </div>
        </div>
      </div>
    </div>
  );
}

export function ResultsTab({ sessionId }: { sessionId: string }) {
  const artifacts = useResource(
    (signal) => api.artifacts(sessionId, signal),
    `results-artifacts-${sessionId}`,
    { intervalMs: 6000 },
  );
  const [selectedId, setSelectedId] = useState<string | null>(null);

  const candidates = useMemo<Artifact[]>(
    () =>
      (artifacts.data ?? [])
        .filter((artifact) => ["results", "analysis"].includes(artifact.kind))
        .sort((a, b) => (a.created_at < b.created_at ? 1 : -1)),
    [artifacts.data],
  );
  const selected = candidates.find((artifact) => artifact.id === selectedId) ?? candidates[0] ?? null;

  const content = useResource(
    (signal) => (selected ? api.artifactContent(selected.id, signal) : Promise.resolve(null)),
    `results-content-${selected?.id ?? "none"}`,
    { enabled: Boolean(selected) },
  );

  const parsed = useMemo(() => {
    if (!content.data || content.data.type !== "text") return null;
    return parseArtifactJson(content.data.data.content);
  }, [content.data]);

  if (artifacts.error && !artifacts.data) {
    return <ErrorState error={artifacts.error} onRetry={artifacts.refresh} />;
  }
  if (!artifacts.data && artifacts.loading) return <LoadingState label="Loading experiment outputs" />;
  if (candidates.length === 0) {
    return (
      <EmptyState
        icon={<IconActivity size={20} />}
        title="No experiment results yet"
        hint="Run the session until the sandbox execution stage completes; results and analysis artifacts will appear here."
      />
    );
  }

  return (
    <div className="stack">
      <div className="row wrap">
        <span className="small muted">Evidence documents:</span>
        {candidates.map((artifact) => (
          <button
            key={artifact.id}
            type="button"
            className={`tab${selected?.id === artifact.id ? " active" : ""}`}
            style={{ border: "1px solid var(--border)" }}
            onClick={() => setSelectedId(artifact.id)}
          >
            <IconFile size={12} />
            {artifact.kind} · {shortId(artifact.id, 8)}
          </button>
        ))}
        <span className="tiny faint right">{formatDateTime(selected?.created_at)}</span>
      </div>

      {content.error && <ErrorState error={content.error} onRetry={content.refresh} />}
      {!content.data && content.loading && <LoadingState label="Loading artifact" />}

      {content.data?.type === "binary" && (
        <div className="banner banner-info">
          <IconFile size={15} />
          <span>This artifact is binary. Open it from the artifacts tab to download it.</span>
        </div>
      )}

      {content.data?.type === "text" && !parsed && (
        <pre className="json-view" style={{ maxHeight: 480 }}>
          {content.data.data.content}
        </pre>
      )}

      {!!parsed && isAnalysisDoc(parsed) && (
        <div className="stack">
          <div className="row wrap tiny faint">
            <span className="mono">artifact {shortId(selected?.id, 12)}</span>
            <span>sha256 {selected?.sha256.slice(0, 16)}…</span>
            <Pill tone="violet">statistical analysis</Pill>
          </div>
          <AnalysisView doc={parsed} />
        </div>
      )}
      {!!parsed && !isAnalysisDoc(parsed) && isResultsDoc(parsed) && (
        <div className="stack">
          <div className="row wrap tiny faint">
            <span className="mono">artifact {shortId(selected?.id, 12)}</span>
            <span>sha256 {selected?.sha256.slice(0, 16)}…</span>
            <Pill tone="cyan">experiment results</Pill>
          </div>
          <ResultsView doc={parsed} />
        </div>
      )}
    </div>
  );
}
