/** Colored status pill. */

import type { ReactNode } from "react";

import { classNames } from "../utils/format";

export function Pill({
  tone = "gray",
  dot = false,
  children,
  title,
}: {
  tone?: string;
  dot?: boolean;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span className={classNames("pill", `tone-${tone}`)} title={title}>
      {dot && <span className="dot" />}
      {children}
    </span>
  );
}

export function Badge({
  tone = "gray",
  children,
  title,
}: {
  tone?: string;
  children: ReactNode;
  title?: string;
}) {
  return (
    <span className={classNames("badge", `tone-${tone}`)} title={title}>
      {children}
    </span>
  );
}
