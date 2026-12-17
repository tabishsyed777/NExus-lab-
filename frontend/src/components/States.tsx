/** Loading, error and empty placeholders shared by every view. */

import type { ReactNode } from "react";

import { ApiError } from "../api/client";
import { IconAlert, IconInbox, IconRefresh } from "./icons";

export function LoadingState({ label = "Loading" }: { label?: string }) {
  return (
    <div className="empty-state" role="status" aria-live="polite">
      <span className="spinner lg" />
      <span className="empty-hint">{label}…</span>
    </div>
  );
}

export function ErrorState({
  error,
  title = "Something went wrong",
  onRetry,
}: {
  error: ApiError | Error | null;
  title?: string;
  onRetry?: () => void;
}) {
  const message = error?.message ?? "Unknown error";
  const hint =
    error instanceof ApiError && error.isNetworkError
      ? "The backend is unreachable. Check that the API server is running, then retry."
      : error instanceof ApiError && error.status === 401
        ? "Authentication is required. Provide a Bearer token to continue."
        : undefined;
  return (
    <div className="error-state" role="alert">
      <span className="icon">
        <IconAlert size={20} />
      </span>
      <span className="error-title">{title}</span>
      <span className="error-hint">{message}</span>
      {hint && <span className="error-hint faint">{hint}</span>}
      {onRetry && (
        <button type="button" className="btn btn-sm mt-2" onClick={onRetry}>
          <IconRefresh size={13} /> Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({
  title,
  hint,
  action,
  icon,
}: {
  title: string;
  hint?: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <div className="empty-state">
      <span className="icon">{icon ?? <IconInbox size={20} />}</span>
      <span className="empty-title">{title}</span>
      {hint && <span className="empty-hint">{hint}</span>}
      {action}
    </div>
  );
}

export function SkeletonLines({ lines = 3, block = false }: { lines?: number; block?: boolean }) {
  return (
    <div aria-hidden="true">
      {block && <div className="skeleton skeleton-block" />}
      {Array.from({ length: lines }, (_, index) => (
        <div
          key={index}
          className="skeleton skeleton-line"
          style={{ width: `${100 - (index % 3) * 18}%` }}
        />
      ))}
    </div>
  );
}
