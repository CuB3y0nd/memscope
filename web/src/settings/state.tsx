import type { ReactNode } from "react";

/** Pair a deployment status label with its visual indicator. */
export function SettingsState({
  positive = false,
  children,
}: {
  positive?: boolean;
  children: ReactNode;
}) {
  return (
    <span className="settings-state" data-positive={positive}>
      <span className="settings-state-dot" aria-hidden="true" />
      <span>{children}</span>
    </span>
  );
}
