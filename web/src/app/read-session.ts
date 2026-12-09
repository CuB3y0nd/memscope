import { useEffect, useMemo, useState } from "react";
import {
  JournalAccessError,
  readJournal,
  type JournalReader,
} from "../journal/client";

const tokenKey = "memscope.journal.read-token";

type Access =
  | { status: "locked"; error?: string }
  | { status: "pending" | "verified"; credential: { token: string } };

function restoreAccess(): Access {
  try {
    const token = sessionStorage.getItem(tokenKey);
    if (token) return { status: "verified", credential: { token } };
  } catch {
    // Tabs with restricted storage can still use a token in memory.
  }
  return { status: "locked" };
}

/**
 * Provide a reader scoped to the active tab credential.
 *
 * A newly entered token persists only after a successful request. A 401 clears
 * the active token and locks the view. An aborted request or a response from
 * an older credential leaves the active access state intact.
 *
 * @returns A reader when access exists, a function to submit a credential, and
 *   the rejection message when the view is locked.
 */
export function useReadSession() {
  const [access, setAccess] = useState(restoreAccess);
  const credential = access.status === "locked" ? null : access.credential;
  const savedToken =
    access.status === "verified" ? access.credential.token : null;

  useEffect(() => {
    try {
      if (savedToken) sessionStorage.setItem(tokenKey, savedToken);
      else sessionStorage.removeItem(tokenKey);
    } catch {
      // Access remains available in memory when tab storage is blocked.
    }
  }, [savedToken]);

  const read = useMemo<JournalReader | null>(() => {
    if (!credential) return null;
    return async (path, signal, body) => {
      try {
        const result = await readJournal(path, credential.token, signal, body);
        if (!signal.aborted) {
          setAccess((current) =>
            current.status === "pending" && current.credential === credential
              ? { status: "verified", credential }
              : current,
          );
        }
        return result;
      } catch (error) {
        if (!signal.aborted && error instanceof JournalAccessError) {
          setAccess((current) =>
            current.status !== "locked" && current.credential === credential
              ? { status: "locked", error: error.message }
              : current,
          );
        }
        throw error;
      }
    };
  }, [credential]);

  function open(token: string) {
    if (token) setAccess({ status: "pending", credential: { token } });
  }

  return {
    read,
    open,
    error: access.status === "locked" ? access.error : undefined,
  };
}
