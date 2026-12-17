/** Toast notifications. */

import { useApp } from "../context/AppContext";
import { IconAlert, IconCheckCircle, IconCircleDot, IconX } from "./icons";

export function Toasts() {
  const { toasts, dismissToast } = useApp();
  if (toasts.length === 0) return null;
  return (
    <div className="toast-stack" role="status" aria-live="polite">
      {toasts.map((toast) => (
        <div key={toast.id} className={`toast toast-${toast.tone}`}>
          <span className="toast-icon">
            {toast.tone === "success" && <IconCheckCircle size={15} />}
            {toast.tone === "error" && <IconAlert size={15} />}
            {toast.tone === "info" && <IconCircleDot size={15} />}
          </span>
          <span>{toast.message}</span>
          <button
            type="button"
            className="toast-close"
            onClick={() => dismissToast(toast.id)}
            aria-label="Dismiss notification"
          >
            <IconX size={12} />
          </button>
        </div>
      ))}
    </div>
  );
}
