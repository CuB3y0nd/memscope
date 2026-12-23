import { Disclosure } from "../../ui/disclosure";
import * as Tabs from "@radix-ui/react-tabs";
import { useState } from "react";
import { SetupSnippet } from "./snippet";
import {
  agentsSample,
  businessTimeSample,
  integrations,
  isIntegration,
  type Integration,
  memorySample,
  openAiSample,
  protectionSample,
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
          Attach your OpenAI client alongside Mem0. The SDK observes approved
          text Chat Completions and records how the task ends.
        </p>
        <SetupSnippet
          label="OpenAI Python example"
          source={openAiSample}
          language="python"
        />
        <p className="text-muted">
          For llama.cpp, set <code>OPENAI_BASE_URL</code> to the local{" "}
          <code>/v1</code> URL. Use <code>sdk.context()</code> if your
          application can identify the exact recall slots it inserts.
        </p>
      </Tabs.Content>
      <Tabs.Content className="sdk-example detail-stack" value="agents">
        <p>
          Pass the observed client to <code>OpenAIChatCompletionsModel</code>{" "}
          and wrap your <code>Runner.run()</code> entry. The client records each
          observed model request. The task decorator records the outcome.
        </p>
        <SetupSnippet
          label="OpenAI Agents SDK example"
          source={agentsSample}
          language="python"
        />
        <p className="text-muted">
          Record tool activity at the actual tool function. This example
          disables the Agents SDK cloud trace export for its run.
        </p>
      </Tabs.Content>
      <Tabs.Content className="sdk-example detail-stack" value="hooks">
        <h3>Tool invocations</h3>
        <p>
          Record the actual arguments and result after the tool runs. If it
          fails, keep the original exception.
        </p>
        <SetupSnippet label="tool hook" source={toolSample} language="python" />
        <Disclosure
          className="content-field"
          label="Session and reference time"
        >
          <p>
            Use the application’s session ID and point to the date it actually
            received and used.
          </p>
          <SetupSnippet
            label="task time and session"
            source={businessTimeSample}
            language="python"
          />
        </Disclosure>
        <Disclosure className="content-field" label="Memory origins">
          <p>
            <code>sdk.context(messages, origins=origins)</code> supplies exact
            message spans and recall slots to the qualified model adapter. The
            SDK checks those spans against the actual request before linking
            them.
          </p>
        </Disclosure>
        <Disclosure className="content-field" label="Startup and shutdown">
          <p>
            A finite workload can wait for connection before accepting its first
            task and drain capture after work stops.
          </p>
          <SetupSnippet
            label="startup and shutdown example"
            source={readinessSample}
            language="python"
          />
        </Disclosure>
      </Tabs.Content>
      <Tabs.Content className="sdk-example detail-stack" value="protection">
        <p>
          To enable reply protection, wrap your existing agent call with{" "}
          <code>sdk.context()</code>. Your context builder maps each inserted
          span to its original recall result and slot.
        </p>
        <SetupSnippet
          label="reply protection example"
          source={protectionSample}
          language="python"
        />
        <p className="text-muted">
          Requires a deployment-provided local protection socket and verified
          recall versions. REPLAY sets these up automatically.
        </p>
      </Tabs.Content>
    </Tabs.Root>
  );
}
