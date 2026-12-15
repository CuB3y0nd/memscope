import { Cable, Copy } from "lucide-react";
import { useState } from "react";

const install = "uv add --editable /path/to/memscope/python/sdk";
const attach = `from memscope import MemScope

sdk = MemScope()
memory = sdk.instrument(memory)`;
const task = `@sdk.task(input=lambda question: question)
def answer(question: str) -> str:
    return application.answer(question)`;

/** Show the existing Python attachment steps and wait for an actual app observation. */
export function ConnectSdk({
  checking,
  refresh,
}: {
  checking: boolean;
  refresh: () => void;
}) {
  return (
    <main className="setup">
      <section className="setup-guide">
        <header className="detail-stack">
          <h1>Connect the SDK</h1>
          <p className="text-muted">
            Add MemScope to your existing Python application.
          </p>
        </header>
        <div className="surface setup-guide-status">
          <div>
            <p className="flex items-center gap-2 font-medium text-accent">
              <Cable size={16} aria-hidden="true" /> Journal reachable
            </p>
            <p role="status" className="mt-1 text-muted">
              {checking
                ? "Checking for app activity…"
                : "Waiting for the first SDK event"}
            </p>
          </div>
          <button
            className="button"
            type="button"
            disabled={checking}
            onClick={refresh}
          >
            Refresh observations
          </button>
        </div>
        <ol className="surface setup-guide-steps">
          <li>
            <h2>1. Install and configure</h2>
            <p>
              Run this from your application project. Replace the path with your
              MemScope checkout.
            </p>
            <Snippet label="install command" source={install} />
            <p>
              Put the deployment-provided <code>memscope-sdk.toml</code> in the
              app’s working directory, or set <code>MEMSCOPE_CONFIG</code> to
              its path. Set the two ingest tokens in the app environment under
              the names in that file.
            </p>
          </li>
          <li>
            <h2>2. Attach to your application</h2>
            <p>
              Initialize MemScope at startup using your existing memory client.
            </p>
            <Snippet label="client attachment" source={attach} />
            <p>
              Wrap the function that handles a task. Adapt the example to your
              handler.
            </p>
            <Snippet label="task handler" source={task} />
          </li>
          <li>
            <h2>3. Run a normal task</h2>
            <p>
              Setup opens automatically when the Journal records an SDK event
              from your application.
            </p>
          </li>
        </ol>
      </section>
    </main>
  );
}

function Snippet({ label, source }: { label: string; source: string }) {
  const [feedback, setFeedback] = useState("");
  return (
    <div className="setup-snippet">
      <pre className="mono">
        <code>{source}</code>
      </pre>
      <div className="flex flex-wrap items-center gap-2">
        <button
          className="button quiet"
          type="button"
          aria-label={`Copy ${label}`}
          onClick={() => {
            void (async () => {
              try {
                await navigator.clipboard.writeText(source);
                setFeedback("Copied");
              } catch {
                setFeedback("Select and copy the snippet.");
              }
            })();
          }}
        >
          <Copy size={14} aria-hidden="true" /> Copy
        </button>
        {feedback && (
          <p role="status" className="text-muted text-sm">
            {feedback}
          </p>
        )}
      </div>
    </div>
  );
}
