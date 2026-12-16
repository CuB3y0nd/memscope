import {
  QueryCache,
  QueryClient,
  QueryClientProvider,
} from "@tanstack/react-query";
import { useRouter } from "@tanstack/react-router";
import { LockKeyhole, LogOut } from "lucide-react";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type SubmitEvent,
  type ReactNode,
} from "react";
import {
  checkSession,
  closeSession,
  JournalError,
  openSession,
  type Session,
} from "../journal/client";
import { Loading } from "../ui/status";
import { SessionContext } from "./session-context";
import { WorkbenchNavigation } from "./navigation";

type Access =
  | { state: "checking" }
  | { state: "locked"; message?: string }
  | { state: "active"; session: Session };

/** Guard every Workbench route with a cookie-backed, memory-only session. */
export function WorkbenchSession({ children }: { children: ReactNode }) {
  const router = useRouter();
  const [access, setAccess] = useState<Access>({ state: "checking" });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    checkSession(controller.signal)
      .then((session) => {
        if (!controller.signal.aborted) setAccess({ state: "active", session });
      })
      .catch((error: unknown) => {
        if (controller.signal.aborted) return;
        setAccess(
          error instanceof JournalError && error.status === 401
            ? { state: "locked" }
            : {
                state: "locked",
                message: "Could not check the Journal session.",
              },
        );
      });
    return () => {
      controller.abort();
    };
  }, [attempt]);

  const activeId = access.state === "active" ? access.session.id : null;
  const endSession = useCallback(
    (message?: string) => {
      const { pathname } = router.state.location;
      if (pathname === "/workbench" || pathname === "/rules") {
        void router.navigate({ to: pathname, search: {}, replace: true });
      } else if (pathname === "/rules/edit") {
        void router.navigate({
          to: "/rules",
          search: {},
          replace: true,
          ignoreBlocker: true,
        });
      }
      setAccess((current) =>
        current.state === "active" && current.session.id === activeId
          ? message === undefined
            ? { state: "locked" }
            : { state: "locked", message }
          : current,
      );
    },
    [activeId, router],
  );

  if (access.state === "checking")
    return (
      <main className="login-screen">
        <Loading>Checking your Journal session…</Loading>
      </main>
    );

  if (access.state === "locked") {
    return (
      <AccessForm
        message={access.message}
        onOpen={(session) => {
          setAccess({ state: "active", session });
        }}
        onRetry={() => {
          setAccess({ state: "checking" });
          setAttempt(attempt + 1);
        }}
      />
    );
  }

  const { session } = access;
  return (
    <SessionScope key={session.id} session={session} onEnd={endSession}>
      {children}
    </SessionScope>
  );
}

function AccessForm({
  message,
  onOpen,
  onRetry,
}: {
  message: string | undefined;
  onOpen: (session: Session) => void;
  onRetry: () => void;
}) {
  const [opening, setOpening] = useState(false);
  const [error, setError] = useState(message);
  const activeRequest = useRef<AbortController>(null);

  useEffect(
    () => () => {
      activeRequest.current?.abort();
    },
    [],
  );

  function submit(event: SubmitEvent<HTMLFormElement>) {
    event.preventDefault();
    if (opening) return;
    const form = event.currentTarget;
    const input = new FormData(form).get("token");
    if (typeof input !== "string" || !input.trim()) return;
    setOpening(true);
    setError(undefined);
    form.reset();
    const controller = new AbortController();
    activeRequest.current = controller;
    openSession(input.trim(), controller.signal)
      .then(onOpen)
      .catch((failure: unknown) => {
        if (controller.signal.aborted) return;
        setOpening(false);
        setError(
          failure instanceof JournalError && failure.status === 401
            ? "The Journal rejected this access token."
            : "Could not open a Journal session.",
        );
      });
  }

  return (
    <main className="login-screen">
      <section className="login-panel">
        <span className="login-icon">
          <LockKeyhole size={22} aria-hidden="true" />
        </span>
        <h1>Open the Workbench</h1>
        <form className="flex flex-col gap-3" onSubmit={submit}>
          <label className="field">
            <span>Workbench access token</span>
            <input required type="password" name="token" autoComplete="off" />
          </label>
          {error && (
            <p role="alert" className="text-danger">
              {error}
            </p>
          )}
          <button className="button primary" disabled={opening} type="submit">
            {opening ? "Opening…" : "Open Workbench"}
          </button>
        </form>
        {message && (
          <button className="button quiet" onClick={onRetry}>
            Check session again
          </button>
        )}
      </section>
    </main>
  );
}

function SessionScope({
  session,
  onEnd,
  children,
}: {
  session: Session;
  onEnd: (message?: string) => void;
  children: ReactNode;
}) {
  const [queryClient] = useState(
    () =>
      new QueryClient({
        queryCache: new QueryCache({
          onError: (error) => {
            if (error instanceof JournalError && error.status === 401)
              onEnd(error.message);
          },
        }),
        defaultOptions: {
          queries: { retry: false, gcTime: 0, refetchOnWindowFocus: "always" },
        },
      }),
  );
  const [busy, setBusy] = useState(false);
  const [updatesDisconnected, setUpdatesDisconnected] = useState(false);
  const [error, setError] = useState<string>();
  const activeRequest = useRef<AbortController>(null);

  useEffect(
    () => () => {
      void queryClient.cancelQueries();
      queryClient.clear();
    },
    [queryClient],
  );

  useEffect(
    () => () => {
      activeRequest.current?.abort();
    },
    [],
  );

  useEffect(() => {
    const request = new AbortController();
    const stream = new EventSource("/v1/updates");
    const refresh = () => {
      // Invalidation normally reuses a first read that's still in flight.
      // A publication may have been withdrawn since that request began.
      void queryClient.cancelQueries({
        type: "active",
        fetchStatus: "fetching",
        predicate: (query) =>
          query.meta?.["revocable"] === true && query.state.data === undefined,
      });
      void queryClient.invalidateQueries();
    };
    function end() {
      if (request.signal.aborted) return;
      stream.close();
      void queryClient.cancelQueries();
      queryClient.clear();
      onEnd("Your session has ended.");
    }
    stream.addEventListener("open", () => {
      setUpdatesDisconnected(false);
      refresh();
    });
    stream.addEventListener("changed", refresh);
    stream.addEventListener("session-ended", end);
    stream.addEventListener("error", () => {
      setUpdatesDisconnected(true);
      void checkSession(request.signal).catch((error: unknown) => {
        if (error instanceof JournalError && error.status === 401) end();
      });
    });
    return () => {
      request.abort();
      stream.close();
    };
  }, [onEnd, queryClient]);

  async function signOut() {
    setBusy(true);
    setError(undefined);
    const controller = new AbortController();
    activeRequest.current = controller;
    try {
      await closeSession(session.csrf_token, controller.signal);
      await queryClient.cancelQueries();
      queryClient.clear();
      onEnd();
    } catch {
      if (controller.signal.aborted) return;
      setError("The Journal could not close this session. Try again.");
      setBusy(false);
    }
  }

  return (
    <SessionContext.Provider value={{ ...session, end: onEnd }}>
      <QueryClientProvider client={queryClient}>
        <div className="app-session">
          <header className="product-header">
            <WorkbenchNavigation />
            <div className="session-actions">
              {error && (
                <p role="alert" className="text-danger">
                  {error}
                </p>
              )}
              <button
                className="button quiet"
                disabled={busy}
                onClick={() => {
                  void signOut();
                }}
              >
                <LogOut aria-hidden="true" size={15} /> Sign out
              </button>
            </div>
          </header>
          <div className="app-content">{children}</div>
          {updatesDisconnected && (
            <p className="updates-status" role="status">
              Live updates disconnected. Reads remain available when the Journal
              responds.
            </p>
          )}
        </div>
      </QueryClientProvider>
    </SessionContext.Provider>
  );
}
