import { createContext, useContext } from "react";
import type { Session } from "../journal/client";

/** Keep sensitive request credentials in the active Workbench session only. */
export const SessionContext = createContext<
  | (Session & {
      end: (message?: string) => void;
    })
  | null
>(null);

/** Get the active session's per-request CSRF token. */
export function useCsrf(): string | undefined {
  return useContext(SessionContext)?.csrf_token;
}

/** Whether the deployed identity has the separate rule management grant. */
export function useCanManageRules(): boolean {
  return useContext(SessionContext)?.can_manage_rules === true;
}
