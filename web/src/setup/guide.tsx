import { Cable } from "lucide-react";
import { SetupSnippet } from "./snippet";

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
          <p role="status" className="flex items-center gap-2 font-medium">
            <Cable size={16} aria-hidden="true" className="text-accent" />
            {checking
              ? "Checking for SDK activity…"
              : "Waiting for the first SDK event"}
          </p>
          <button
            className="button"
            type="button"
            disabled={checking}
            onClick={refresh}
          >
            Check for SDK events
          </button>
        </div>
        <ol className="surface setup-guide-steps">
          <li>
            <h2>1. Install and configure</h2>
            <p>
              Run this from your application project. Replace the path with your
              MemScope checkout.
            </p>
            <SetupSnippet
              label="install command"
              source={install}
              language="bash"
            />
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
            <SetupSnippet
              label="client attachment"
              source={attach}
              language="python"
            />
            <p>
              Wrap the function that handles a task. Adapt the example to your
              handler.
            </p>
            <SetupSnippet
              label="task handler"
              source={task}
              language="python"
            />
          </li>
          <li>
            <h2>3. Run a normal task</h2>
            <p>
              Setup opens automatically when MemScope receives an SDK event from
              your application.
            </p>
          </li>
        </ol>
      </section>
    </main>
  );
}
