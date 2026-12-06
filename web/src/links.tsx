import type { ReactNode } from "react";

type ScopedLink = { source: string; id: string; children: ReactNode };

export function EventLink({ source, id, children }: ScopedLink) {
  return (
    <a
      href={`#/timeline/${encodeURIComponent(source)}/${encodeURIComponent(id)}`}
    >
      {children}
    </a>
  );
}

export function VersionLink({
  id,
  children,
}: {
  id: string;
  children: ReactNode;
}) {
  return <a href={`#/memories/${encodeURIComponent(id)}`}>{children}</a>;
}

export function RunLink({ source, id, children }: ScopedLink) {
  return (
    <a href={`#/runs/${encodeURIComponent(source)}/${encodeURIComponent(id)}`}>
      {children}
    </a>
  );
}
