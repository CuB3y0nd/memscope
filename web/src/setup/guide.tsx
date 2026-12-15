import * as Tabs from "@radix-ui/react-tabs";
import { Cable } from "lucide-react";
import { useRef, useState } from "react";
import { SdkExamples } from "./integration/examples";
import type { Integration } from "./integration/samples";
import { SetupSnippet } from "./snippet";

const install = "uv add --editable /path/to/memscope/python/sdk";

const steps = [
  { id: "install", label: "Install" },
  { id: "integrate", label: "Integrate" },
  { id: "connect", label: "Connect" },
] as const;

type Step = (typeof steps)[number]["id"];

/** Guide first-time SDK setup and wait for an authorized connection. */
export function ConnectSdk({
  checking,
  refresh,
}: {
  checking: boolean;
  refresh: () => void;
}) {
  const [step, setStep] = useState<Step>("install");
  const [example, setExample] = useState<Integration>("memory");
  const controls = useRef<Partial<Record<Step, HTMLButtonElement | null>>>({});
  const goTo = (next: Step) => {
    setStep(next);
    controls.current[next]?.focus();
  };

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
            Waiting for the SDK to connect
          </p>
          <button
            className="button"
            type="button"
            disabled={checking}
            aria-busy={checking}
            onClick={refresh}
          >
            Check SDK connection
          </button>
        </div>
        <Tabs.Root
          value={step}
          activationMode="manual"
          onValueChange={(value) => {
            const next = steps.find(({ id }) => id === value);
            if (next) setStep(next.id);
          }}
          className="surface"
        >
          <Tabs.List className="setup-guide-steps" aria-label="SDK setup steps">
            {steps.map(({ id, label }, index) => (
              <Tabs.Trigger
                key={id}
                value={id}
                ref={(button) => {
                  controls.current[id] = button;
                }}
              >
                <span aria-hidden="true">{index + 1}</span>
                {label}
              </Tabs.Trigger>
            ))}
          </Tabs.List>
          <Tabs.Content className="setup-guide-step" value="install">
            <h2>Install and configure the SDK</h2>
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
              Set <code>MEMSCOPE_SDK_TOKEN</code> in your application’s
              environment using the SDK token supplied by your deployment. If
              your server uses a different address or port than{" "}
              <code>http://127.0.0.1:5700</code>, set <code>MEMSCOPE_URL</code>{" "}
              to its origin. Use HTTPS for remote servers.
            </p>
            <div className="setup-guide-actions">
              <button
                className="button primary"
                type="button"
                onClick={() => {
                  goTo("integrate");
                }}
              >
                Choose an integration
              </button>
            </div>
          </Tabs.Content>
          <Tabs.Content className="setup-guide-step" value="integrate">
            <h2>Attach to your application</h2>
            <SdkExamples selected={example} onSelect={setExample} />
            <div className="setup-guide-actions">
              <button
                className="button"
                type="button"
                onClick={() => {
                  goTo("install");
                }}
              >
                Back to installation
              </button>
              <button
                className="button primary"
                type="button"
                onClick={() => {
                  goTo("connect");
                }}
              >
                Continue to connection
              </button>
            </div>
          </Tabs.Content>
          <Tabs.Content className="setup-guide-step" value="connect">
            <h2>Start your application</h2>
            <p>
              The SDK checks its connection at startup. Setup opens
              automatically once the connection is confirmed.
            </p>
            <div className="setup-guide-actions">
              <button
                className="button"
                type="button"
                onClick={() => {
                  goTo("integrate");
                }}
              >
                Back to examples
              </button>
            </div>
          </Tabs.Content>
        </Tabs.Root>
      </section>
    </main>
  );
}
