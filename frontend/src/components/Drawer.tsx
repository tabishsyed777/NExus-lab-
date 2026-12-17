/** Side drawer used by the artifact viewer. */

import { useEffect, type ReactNode } from "react";
import { createPortal } from "react-dom";

import { IconX } from "./icons";

export function Drawer({
  title,
  subtitle,
  onClose,
  children,
  actions,
}: {
  title: ReactNode;
  subtitle?: ReactNode;
  onClose: () => void;
  children: ReactNode;
  actions?: ReactNode;
}) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return createPortal(
    <div
      className="drawer-backdrop"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="drawer" role="dialog" aria-modal="true">
        <div className="drawer-header">
          <div style={{ minWidth: 0 }}>
            <div className="drawer-title truncate">{title}</div>
            {subtitle && <div className="small muted truncate">{subtitle}</div>}
          </div>
          <div className="right row">
            {actions}
            <button type="button" className="btn btn-ghost btn-icon btn-sm" onClick={onClose} aria-label="Close drawer">
              <IconX size={14} />
            </button>
          </div>
        </div>
        <div className="drawer-body">{children}</div>
      </div>
    </div>,
    document.body,
  );
}
