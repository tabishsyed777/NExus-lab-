/** Bearer-token dialog: the API is optionally protected with NEXUS_API_KEY. */

import { useState } from "react";

import { ApiError, api } from "../api/client";
import { useApp } from "../context/AppContext";
import { Modal } from "./Modal";

export function AuthDialog() {
  const { authOpen, setAuthOpen, token, updateToken, toast } = useApp();
  const [value, setValue] = useState(token ?? "");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  if (!authOpen) return null;

  const saveAndTest = async () => {
    setBusy(true);
    setError(null);
    updateToken(value.trim() || null);
    try {
      await api.stats();
      toast("API token accepted", "success");
      setAuthOpen(false);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setError("The backend rejected this token (401).");
      } else if (err instanceof ApiError && err.isNetworkError) {
        setError("Backend unreachable - token saved, but the API could not be reached.");
      } else {
        setError(err instanceof Error ? err.message : "Token check failed");
      }
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal
      title="API authentication"
      onClose={() => setAuthOpen(false)}
      footer={
        <>
          <button
            type="button"
            className="btn btn-ghost"
            onClick={() => {
              updateToken(null);
              setValue("");
              toast("API token cleared", "info");
            }}
          >
            Clear token
          </button>
          <button type="button" className="btn btn-primary" onClick={saveAndTest} disabled={busy}>
            {busy && <span className="spinner" />} Save &amp; test
          </button>
        </>
      }
    >
      <div className="stack">
        <p className="small muted">
          The API only requires a token when the backend runs with <code>NEXUS_API_KEY</code> set.
          The token is stored in this browser&apos;s local storage and sent as an
          <code> Authorization: Bearer</code> header.
        </p>
        <label className="field">
          <span className="label">Bearer token</span>
          <input
            className="input"
            type="password"
            autoComplete="off"
            placeholder="paste the API key"
            value={value}
            onChange={(event) => setValue(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") void saveAndTest();
            }}
          />
        </label>
        {error && <div className="field-error">{error}</div>}
        <div className="tiny faint">
          Current status: {token ? "a token is configured" : "no token configured"}.
        </div>
      </div>
    </Modal>
  );
}
