import type { ReactNode } from "react";

/** Keep a settings section's purpose alongside its controls at wide widths. */
export function SettingsSection({
  id,
  title,
  description,
  action,
  children,
}: {
  id: string;
  title: string;
  description: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section
      id={id}
      aria-labelledby={`${id}-title`}
      className="settings-section"
    >
      <header className="settings-section-label">
        <h2 id={`${id}-title`}>{title}</h2>
        <p>{description}</p>
        {action && <div className="settings-section-action">{action}</div>}
      </header>
      <div className="surface settings-panel">{children}</div>
    </section>
  );
}
