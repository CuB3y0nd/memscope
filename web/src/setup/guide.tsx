import { Cable } from "lucide-react";
import { SetupSnippet } from "./snippet";

const install = "uv add --editable /path/to/memscope/python/sdk";
const attach = `from memscope import MemScope

sdk = MemScope()
memory = sdk.instrument(memory)`;
const task = `@sdk.task(input=lambda question: question)
def answer(question: str) -> str:
    return application.answer(question)`;

/** Show how to attach the SDK and wait for an authorized connection. */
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
            See how your application stores, retrieves, and uses memory.
          </p>
        </header>
        <div className="surface setup-guide-status">
          <p role="status" className="flex items-center gap-2 font-medium">
            <Cable size={16} aria-hidden="true" className="text-accent" />
            {checking
              ? "Checking SDK connection…"
              : "Waiting for the SDK to connect"}
          </p>
          <button
            className="button"
            type="button"
            disabled={checking}
            onClick={refresh}
          >
            Check SDK connection
          </button>
        </div>
        <ol className="surface setup-guide-steps">
          <li>
            <h2>1. Install and configure</h2>
            <p>
              For Python, run this from your application project and replace the
              path with your MemScope checkout.
            </p>
            <SetupSnippet
              label="install command"
              source={install}
              language="bash"
            />
            <p>
              Use the <code>memscope-sdk.toml</code> supplied by your deployment
              to tell the SDK where to send activity and which sources to use.
              Put it in the app’s working directory or point{" "}
              <code>MEMSCOPE_CONFIG</code> to it. Set the source tokens in the
              app’s environment using the names listed in the file.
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
            <h2>3. Start your application</h2>
            <p>
              The SDK checks its connection at startup. Setup opens
              automatically once the connection is confirmed.
            </p>
          </li>
        </ol>
      </section>
    </main>
  );
}
