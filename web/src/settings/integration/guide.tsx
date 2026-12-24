import * as Tabs from "@radix-ui/react-tabs";
import { useRef, useState } from "react";
import { SettingsState } from "../state";
import { SdkExamples } from "./examples";
import type { Integration } from "./samples";
import { SetupSnippet } from "./snippet";

const install = "uv add --editable /path/to/memscope/python/sdk";

const steps = [
  { id: "install", label: "Install" },
  { id: "integrate", label: "Integrate" },
  { id: "connect", label: "Connect" },
] as const;

type Step = (typeof steps)[number]["id"];

/** Guide SDK installation and open Settings after a confirmed startup exchange. */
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
    <main className="workbench-page">
      <header className="workbench-header">
        <h1>Connect the SDK</h1>
      </header>
      <div className="workbench-body setup-layout">
        <Tabs.Root
          value={step}
          activationMode="manual"
          onValueChange={(value) => {
            const next = steps.find(({ id }) => id === value);
            if (next) setStep(next.id);
          }}
          className="setup-guide"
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
          <div className="surface setup-guide-panel">
            <Tabs.Content className="setup-guide-step" value="install">
              <div className="setup-guide-instructions">
                <h2>Install the SDK</h2>
                <p>
                  Run this in your Python application project. Replace the path
                  with your MemScope checkout.
                </p>
              </div>
              <SetupSnippet
                label="install command"
                source={install}
                language="bash"
              />
              <dl className="setup-environment">
                <div>
                  <dt>
                    <code>MEMSCOPE_SDK_TOKEN</code>
                  </dt>
                  <dd>
                    Set this in your application’s environment using the SDK
                    token from your deployment.
                  </dd>
                </div>
                <div>
                  <dt>
                    <code>MEMSCOPE_URL</code>
                  </dt>
                  <dd>
                    Use <code>{window.location.origin}</code> if your
                    application can reach this address. For containers or remote
                    applications, use their reachable MemScope URL.
                  </dd>
                </div>
              </dl>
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
              <div className="setup-guide-instructions">
                <h2>Attach to your application</h2>
                <p>
                  Choose an example that matches the clients and hooks you use.
                </p>
              </div>
              <SdkExamples selected={example} onSelect={setExample} />
              <div className="setup-guide-actions">
                <button
                  className="button quiet"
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
              <div className="setup-guide-instructions">
                <h2>Start your application</h2>
                <p>
                  Settings opens automatically after the SDK checks in at
                  startup.
                </p>
              </div>
              <p className="setup-connect-help">
                If the connection stays pending, check the SDK token and the
                server address from your application’s environment.
              </p>
              <div className="setup-guide-actions">
                <button
                  className="button quiet"
                  type="button"
                  onClick={() => {
                    goTo("integrate");
                  }}
                >
                  Back to examples
                </button>
              </div>
            </Tabs.Content>
          </div>
          <div className="setup-guide-status">
            <p role="status">
              <SettingsState>Waiting for the SDK to connect</SettingsState>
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
        </Tabs.Root>
      </div>
    </main>
  );
}
