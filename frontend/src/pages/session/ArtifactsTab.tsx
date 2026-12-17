/** Artifact browser with an in-place viewer for text, JSON and report artifacts. */

import { useMemo, useState } from "react";

import { api } from "../../api/client";
import type { Artifact } from "../../api/types";
import { Drawer } from "../../components/Drawer";
import { JsonView } from "../../components/JsonView";
import { Markdown } from "../../components/Markdown";
import { Pill } from "../../components/Pill";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { IconDownload, IconEye, IconFile } from "../../components/icons";
import { parseArtifactJson } from "../../features/results";
import { useResource } from "../../hooks/useResource";
import { formatBytes, formatDateTime, relativeTime, shortId } from "../../utils/format";

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function ArtifactText({ kind, content }: { kind: string; content: string }) {
  const parsed = useMemo(() => parseArtifactJson(content), [content]);
  if (parsed !== null) return <JsonView value={parsed} />;
  if (kind === "report") return <Markdown text={content} />;
  return (
    <pre className="json-view" style={{ maxHeight: 540 }}>
      {content}
    </pre>
  );
}

export function ArtifactsTab({ sessionId }: { sessionId: string }) {
  const artifacts = useResource(
    (signal) => api.artifacts(sessionId, signal),
    `session-artifacts-${sessionId}`,
    { intervalMs: 8000 },
  );
  const [kind, setKind] = useState("");
  const [openId, setOpenId] = useState<string | null>(null);
  const [downloading, setDownloading] = useState(false);

  const kinds = useMemo(
    () => Array.from(new Set((artifacts.data ?? []).map((artifact) => artifact.kind))).sort(),
    [artifacts.data],
  );
  const visible = (artifacts.data ?? []).filter((artifact) => !kind || artifact.kind === kind);
  const open: Artifact | null = artifacts.data?.find((artifact) => artifact.id === openId) ?? null;

  const detail = useResource(
    (signal) => (open ? api.artifact(open.id, signal) : Promise.resolve(null)),
    `artifact-detail-${openId ?? "none"}`,
    { enabled: Boolean(open) },
  );
  const shown = detail.data ?? open;

  const content = useResource(
    (signal) => (open ? api.artifactContent(open.id, signal) : Promise.resolve(null)),
    `artifact-content-${openId ?? "none"}`,
    { enabled: Boolean(open) },
  );

  const download = async () => {
    if (!open) return;
    setDownloading(true);
    try {
      const result = await api.artifactContent(open.id);
      if (result.type === "binary") {
        downloadBlob(result.blob, `${open.kind}-${shortId(open.id, 8)}.bin`);
      } else {
        downloadBlob(
          new Blob([result.data.content], { type: "text/plain" }),
          `${open.kind}-${shortId(open.id, 8)}.txt`,
        );
      }
    } finally {
      setDownloading(false);
    }
  };

  return (
    <div className="stack">
      <div className="row wrap" style={{ gap: 6 }}>
        <button
          type="button"
          className={`tab${kind === "" ? " active" : ""}`}
          style={{ border: "1px solid var(--border)" }}
          onClick={() => setKind("")}
        >
          All kinds
        </button>
        {kinds.map((item) => (
          <button
            key={item}
            type="button"
            className={`tab${kind === item ? " active" : ""}`}
            style={{ border: "1px solid var(--border)" }}
            onClick={() => setKind(item)}
          >
            {item}
          </button>
        ))}
        <Pill tone="gray">{visible.length} artifacts</Pill>
      </div>

      {artifacts.error && <ErrorState error={artifacts.error} onRetry={artifacts.refresh} />}
      {!artifacts.data && artifacts.loading && <LoadingState label="Loading artifacts" />}
      {artifacts.data && visible.length === 0 && (
        <EmptyState
          icon={<IconFile size={20} />}
          title="No artifacts"
          hint="Everything the agents produce is stored as content-addressed evidence."
        />
      )}

      {visible.length > 0 && (
        <div className="card">
          <div className="card-body tight">
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th>Kind</th>
                    <th>Artifact</th>
                    <th className="num">Size</th>
                    <th>Created</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {visible.map((artifact) => (
                    <tr key={artifact.id}>
                      <td>
                        <span className="artifact-kind">{artifact.kind}</span>
                      </td>
                      <td className="mono">{shortId(artifact.id, 12)}</td>
                      <td className="num mono">{formatBytes(artifact.size_bytes)}</td>
                      <td className="muted nowrap">{relativeTime(artifact.created_at)}</td>
                      <td className="num">
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => setOpenId(artifact.id)}
                        >
                          <IconEye size={12} /> View
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {open && shown && (
        <Drawer
          title={`${shown.kind} artifact`}
          subtitle={shown.path}
          onClose={() => setOpenId(null)}
          actions={
            <button type="button" className="btn btn-sm" onClick={download} disabled={downloading}>
              {downloading ? <span className="spinner" /> : <IconDownload size={12} />} Download
            </button>
          }
        >
          <div className="stack">
            <dl className="detail-list">
              <dt>Artifact id</dt>
              <dd className="mono">{shown.id}</dd>
              <dt>SHA-256</dt>
              <dd className="mono tiny" style={{ wordBreak: "break-all" }}>
                {shown.sha256}
              </dd>
              <dt>Size</dt>
              <dd>{formatBytes(shown.size_bytes)}</dd>
              <dt>Created</dt>
              <dd>{formatDateTime(shown.created_at)}</dd>
            </dl>
            <hr className="divider" />
            {content.error && <ErrorState error={content.error} onRetry={content.refresh} />}
            {!content.data && content.loading && <LoadingState label="Loading artifact content" />}
            {content.data?.type === "binary" && (
              <div className="banner banner-info">
                <IconFile size={15} />
                <span>Binary artifact - use the download action to save it.</span>
              </div>
            )}
            {content.data?.type === "text" && (
              <ArtifactText kind={shown.kind} content={content.data.data.content} />
            )}
          </div>
        </Drawer>
      )}
    </div>
  );
}
