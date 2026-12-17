/** Collapsible JSON tree viewer. */

import { useState } from "react";

function isPrimitive(value: unknown): boolean {
  return value === null || ["string", "number", "boolean"].includes(typeof value);
}

function Primitive({ value }: { value: unknown }) {
  if (value === null) return <span className="json-null">null</span>;
  if (typeof value === "string") {
    const shown = value.length > 600 ? `${value.slice(0, 600)}…` : value;
    return <span className="json-string">&quot;{shown}&quot;</span>;
  }
  if (typeof value === "number") return <span className="json-number">{String(value)}</span>;
  if (typeof value === "boolean")
    return <span className="json-boolean">{value ? "true" : "false"}</span>;
  return <span className="json-null">undefined</span>;
}

function JsonNode({
  name,
  value,
  depth,
}: {
  name: string | null;
  value: unknown;
  depth: number;
}) {
  const [open, setOpen] = useState(depth < 3);
  const key = name !== null ? <span className="json-key">&quot;{name}&quot;: </span> : null;

  if (isPrimitive(value)) {
    return (
      <div className="json-row">
        {key}
        <Primitive value={value} />
      </div>
    );
  }

  const entries: Array<[string, unknown]> = Array.isArray(value)
    ? value.map((item, index) => [String(index), item])
    : Object.entries(value as Record<string, unknown>);
  const bracket = Array.isArray(value) ? ["[", "]"] : ["{", "}"];

  if (entries.length === 0) {
    return (
      <div className="json-row">
        {key}
        <span className="json-bracket">
          {bracket[0]}
          {bracket[1]}
        </span>
      </div>
    );
  }

  return (
    <div>
      <div className="json-row">
        <span
          className="json-toggle"
          role="button"
          tabIndex={0}
          aria-expanded={open}
          onClick={() => setOpen((o) => !o)}
          onKeyDown={(event) => {
            if (event.key === "Enter" || event.key === " ") setOpen((o) => !o);
          }}
        >
          {open ? "▾" : "▸"}
        </span>
        {key}
        <span className="json-bracket">
          {bracket[0]}
          {!open && (
            <>
              <span className="json-count"> {entries.length} items </span>
              {bracket[1]}
            </>
          )}
        </span>
      </div>
      {open && (
        <div className="json-row">
          {entries.map(([entryKey, entryValue]) => (
            <JsonNode key={entryKey} name={entryKey} value={entryValue} depth={depth + 1} />
          ))}
          <div className="json-row json-bracket">{bracket[1]}</div>
        </div>
      )}
    </div>
  );
}

export function JsonView({ value }: { value: unknown }) {
  return (
    <div className="json-view">
      <JsonNode name={null} value={value} depth={0} />
    </div>
  );
}
