import { createContext, useContext } from "react";
import type { Session } from "../journal/client";

/** Keep sensitive request credentials in the active Workbench session only. */
export const SessionContext = createContext<Session | null>(null);

/** Get the active session's per-request CSRF token. */
export function useCsrf(): string | undefined {
  return useContext(SessionContext)?.csrf_token;
}
