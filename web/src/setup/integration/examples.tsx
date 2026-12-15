import * as Tabs from "@radix-ui/react-tabs";
import { useState } from "react";
import { SetupSnippet } from "../snippet";
import {
  agentsSample,
  businessTimeSample,
  integrations,
  isIntegration,
  type Integration,
  memorySample,
  openAiSample,
  readinessSample,
  toolSample,
} from "./samples";

/** Browse Python SDK examples by application integration. */
export function SdkExamples({
  selected,
  onSelect,
}: {
  selected?: Integration;
  onSelect?: (value: Integration) => void;
}) {
  const [choice, setChoice] = useState<Integration>("memory");

  return (
    <Tabs.Root
      value={selected ?? choice}
      onValueChange={(value) => {
        if (!isIntegration(value)) return;
        if (onSelect) onSelect(value);
        else setChoice(value);
      }}
    >
      <Tabs.List
        className="setup-examples-tabs"
        aria-label="Python integrations"
      >
        {integrations.map(({ id, label }) => (
          <Tabs.Trigger key={id} value={id}>
            {label}
          </Tabs.Trigger>
        ))}
      </Tabs.List>
      <Tabs.Content className="sdk-example detail-stack" value="memory">
        <p>
          Attach your existing Mem0 client to observe supported writes, updates,
          deletions, and recalls. Pass the returned client to your application.
        </p>
        <SetupSnippet
          label="memory instrumentation"
          source={memorySample}
          language="python"
        />
      </Tabs.Content>
      <Tabs.Content className="sdk-example detail-stack" value="openai">
        <p>
          Keep your existing OpenAI client and model. The task scope records
          completion, and <code>record_context()</code> captures the approved
          request fields and response text at the actual client call.
        </p>
        <SetupSnippet
          label="OpenAI Python example"
          source={openAiSample}
          language="python"
        />
        <p className="text-muted">
          For a local Llama deployment, point <code>OPENAI_BASE_URL</code> at
          its OpenAI-compatible endpoint. This hook records request evidence
          with unverified memory origins.
        </p>
      </Tabs.Content>
      <Tabs.Content className="sdk-example detail-stack" value="agents">
        <p>
          Wrap your existing <code>Runner.run()</code> entry point. The task
          decorator records the approved input and observes the return, error,
          or cancellation. Your agent keeps its existing model, tools, and
          instructions.
        </p>
        <SetupSnippet
          label="OpenAI Agents SDK example"
          source={agentsSample}
          language="python"
        />
        <p className="text-muted">
          Record model requests at the provider call and tool activity at the
          actual tool function. The task decorator alone observes the task
          boundary.
        </p>
      </Tabs.Content>
      <Tabs.Content className="sdk-example detail-stack" value="hooks">
        <h3>Tool invocations</h3>
        <p>
          Record the actual arguments and result after the tool runs. If it
          fails, keep the original exception.
        </p>
        <SetupSnippet label="tool hook" source={toolSample} language="python" />
        <details className="content-field">
          <summary>Session and reference time</summary>
          <p>
            Use the application’s session ID and point to the date it actually
            received and used.
          </p>
          <SetupSnippet
            label="task time and session"
            source={businessTimeSample}
            language="python"
          />
        </details>
        <details className="content-field">
          <summary>Memory origins</summary>
          <p>
            <code>sdk.context(messages, origins=origins)</code> supplies exact
            message spans and recall slots to a qualified model adapter. With a
            manual OpenAI request hook, verified origin mapping is unavailable.
          </p>
        </details>
        <details className="content-field">
          <summary>Startup and shutdown</summary>
          <p>
            A finite workload can wait for connection before accepting its first
            task and drain capture after work stops.
          </p>
          <SetupSnippet
            label="startup and shutdown example"
            source={readinessSample}
            language="python"
          />
        </details>
      </Tabs.Content>
    </Tabs.Root>
  );
}
