/** Research memory: browse records or run an offline semantic search. */

import { useMemo, useState } from "react";

import { api } from "../../api/client";
import { JsonView } from "../../components/JsonView";
import { Pill } from "../../components/Pill";
import { EmptyState, ErrorState, LoadingState } from "../../components/States";
import { IconDatabase, IconSearch, IconX } from "../../components/icons";
import { useResource } from "../../hooks/useResource";
import { relativeTime } from "../../utils/format";

function verificationTone(status: string): string {
  switch (status) {
    case "CONFIRMED":
      return "green";
    case "SUPPORTED":
      return "cyan";
    case "REFUTED":
      return "red";
    case "SUPERSEDED":
      return "gray";
    default:
      return "amber";
  }
}

export function MemoryTab({ sessionId }: { sessionId: string }) {
  const [query, setQuery] = useState("");
  const [submitted, setSubmitted] = useState("");
  const [category, setCategory] = useState("");

  const records = useResource(
    (signal) => api.memory(sessionId, undefined, 50, signal),
    `session-memory-${sessionId}`,
    { intervalMs: 8000 },
  );
  const search = useResource(
    (signal) =>
      submitted ? api.memory(sessionId, submitted, 12, signal) : Promise.resolve(null),
    `session-memory-search-${sessionId}-${submitted}`,
    { enabled: submitted !== "" },
  );

  const allRecords = useMemo(() => records.data?.records ?? [], [records.data]);
  const categories = useMemo(
    () => Array.from(new Set(allRecords.map((record) => record.category))).sort(),
    [allRecords],
  );
  const visibleRecords = allRecords.filter(
    (record) => !category || record.category === category,
  );
  const hits = search.data?.hits ?? [];

  const submit = () => setSubmitted(query.trim());

  return (
    <div className="stack">
      <div className="row wrap">
        <form
          className="search-box"
          onSubmit={(event) => {
            event.preventDefault();
            submit();
          }}
        >
          <IconSearch size={14} />
          <input
            className="input"
            placeholder="Search memory (TF-IDF cosine ranking)…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
        </form>
        <button type="button" className="btn btn-primary" onClick={submit}>
          Search
        </button>
        {submitted && (
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => {
              setSubmitted("");
              setQuery("");
            }}
          >
            <IconX size={12} /> Clear
          </button>
        )}
        <Pill tone="gray">{allRecords.length} records</Pill>
      </div>

      {submitted ? (
        <div className="stack">
          <div className="small muted">
            Ranking for <strong>“{submitted}”</strong> - offline TF-IDF cosine similarity over
            stored memory.
          </div>
          {search.error && <ErrorState error={search.error} onRetry={search.refresh} />}
          {!search.data && search.loading && <LoadingState label="Searching memory" />}
          {search.data && hits.length === 0 && (
            <EmptyState title="No memory matches" hint="Try different keywords or browse all records." />
          )}
          {hits.map((hit) => (
            <div key={hit.record_id} className="memory-hit">
              <div className="row wrap" style={{ gap: 8 }}>
                <Pill tone="violet">{hit.category}</Pill>
                <Pill tone={verificationTone(hit.verification_status)}>
                  {hit.verification_status}
                </Pill>
                <span className="row right" style={{ gap: 8 }}>
                  <span className="score-bar">
                    <span style={{ width: `${Math.round(hit.score * 100)}%` }} />
                  </span>
                  <span className="tiny mono muted">{hit.score.toFixed(3)}</span>
                </span>
              </div>
              <div className="small">{hit.content}</div>
              {Object.keys(hit.provenance).length > 0 && (
                <details>
                  <summary className="tiny faint" style={{ cursor: "pointer" }}>
                    provenance
                  </summary>
                  <div className="mt-2">
                    <JsonView value={hit.provenance} />
                  </div>
                </details>
              )}
            </div>
          ))}
        </div>
      ) : (
        <div className="stack">
          <div className="row wrap" style={{ gap: 6 }}>
            <button
              type="button"
              className={`tab${category === "" ? " active" : ""}`}
              style={{ border: "1px solid var(--border)" }}
              onClick={() => setCategory("")}
            >
              All categories
            </button>
            {categories.map((item) => (
              <button
                key={item}
                type="button"
                className={`tab${category === item ? " active" : ""}`}
                style={{ border: "1px solid var(--border)" }}
                onClick={() => setCategory(item)}
              >
                {item}
              </button>
            ))}
          </div>

          {records.error && <ErrorState error={records.error} onRetry={records.refresh} />}
          {!records.data && records.loading && <LoadingState label="Loading memory records" />}
          {records.data && visibleRecords.length === 0 && (
            <EmptyState
              icon={<IconDatabase size={20} />}
              title="No memory records yet"
              hint="The memory agent persists findings, failed experiments and open questions at the end of a research run."
            />
          )}
          {visibleRecords.map((record) => (
            <div key={record.id} className="memory-hit">
              <div className="row wrap" style={{ gap: 8 }}>
                <Pill tone="violet">{record.category}</Pill>
                <Pill tone={verificationTone(record.verification_status)}>
                  {record.verification_status}
                </Pill>
                {record.tags.map((tag) => (
                  <span key={tag} className="cap-chip">
                    {tag}
                  </span>
                ))}
                <span className="tiny faint right">{relativeTime(record.created_at)}</span>
              </div>
              <div className="small">{record.content}</div>
              {Object.keys(record.provenance).length > 0 && (
                <details>
                  <summary className="tiny faint" style={{ cursor: "pointer" }}>
                    provenance
                  </summary>
                  <div className="mt-2">
                    <JsonView value={record.provenance} />
                  </div>
                </details>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
