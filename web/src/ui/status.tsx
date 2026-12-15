import { AlertCircle, CircleHelp } from "lucide-react";
import type { ReactNode } from "react";
import { JournalError } from "../journal/client";

/** Show the reason a Journal read failed without echoing sensitive input. */
export function ReadError({ error }: { error: Error }) {
  const message =
    error instanceof JournalError
      ? error.message
      : "The Journal response could not be read.";
  return (
    <p className="notice error" role="alert">
      <AlertCircle aria-hidden="true" size={17} /> {message}
    </p>
  );
}

/** Announce a pending read without inserting a visible placeholder. */
export function Loading({ children }: { children: ReactNode }) {
  return (
    <span className="sr-only" role="status">
      {children}
    </span>
  );
}

/** Describe an unavailable capability or missing observation without implying a result. */
export function Unknown({ children }: { children: ReactNode }) {
  return (
    <p className="notice">
      <CircleHelp aria-hidden="true" size={17} /> {children}
    </p>
  );
}
