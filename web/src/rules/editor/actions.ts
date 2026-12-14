import { useContext, useEffect, useRef, useState } from "react";
import { SessionContext } from "../../app/session-context";
import { JournalError } from "../../journal/client";

type RequestKind =
  "check" | "format" | "save" | "review" | "approve" | "discard" | "revoke";

function explain(error: unknown) {
  if (error instanceof JournalError) {
    switch (error.status) {
      case 401:
        return "This session ended. Sign in to open the editor again.";
      case 403:
        return "The Journal did not authorize this action.";
      case 404:
        return "This approval or draft is unavailable.";
      case 409:
        return "This draft or approval changed. Reopen the latest revision before continuing.";
      case 413:
        return "The file exceeds the MemSpec source limit.";
      case 422:
        return "The selected rule or mode requires capabilities unavailable in this Journal.";
      case 400:
        return "Check the source, registered scope, and approval settings.";
    }
  }
  return "The Journal did not confirm this action. Retry the same request to recover its result.";
}

/** Cancel editor requests on unmount and keep save and review actions serialized. */
export function useEditorRequest() {
  const session = useContext(SessionContext);
  const active = useRef<AbortController | null>(null);
  const [pending, setPending] = useState<RequestKind>();
  const [error, setError] = useState<string>();

  useEffect(
    () => () => {
      active.current?.abort();
    },
    [],
  );

  function cancel() {
    active.current?.abort();
    active.current = null;
    setPending(undefined);
  }

  async function run<T>(
    kind: RequestKind,
    operation: (signal: AbortSignal, csrf: string) => Promise<T>,
    finish: (value: T) => void,
  ) {
    if (!session || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setPending(kind);
    setError(undefined);
    try {
      const value = await operation(controller.signal, session.csrf_token);
      if (!controller.signal.aborted) finish(value);
    } catch (failure) {
      if (controller.signal.aborted) return;
      if (failure instanceof JournalError && failure.status === 401)
        session.end(failure.message);
      else setError(explain(failure));
    } finally {
      if (active.current === controller) {
        active.current = null;
        setPending(undefined);
      }
    }
  }

  return { pending, error, setError, cancel, run };
}
