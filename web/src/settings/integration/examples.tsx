import { SelectField } from "../../ui/select-field";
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
        <HookExamples />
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

const hooks = [
  {
    value: "tools",
    label: "Tool calls",
    description:
      "Record the tool’s arguments and result at the call boundary. Propagate the original exception if it fails.",
    source: toolSample,
  },
  {
    value: "time",
    label: "Session and reference time",
    description:
      "Use your application’s session ID and the reference date it actually receives and uses.",
    source: businessTimeSample,
  },
  {
    value: "origins",
    label: "Memory origins",
    description:
      "Map the exact message spans to the original recall slots. MemScope checks the mapping against the submitted request.",
    source:
      "with sdk.context(messages, origins=origins):\n    response = client.chat.completions.create(model=model, messages=messages)",
  },
  {
    value: "startup",
    label: "Startup and shutdown",
    description:
      "A finite workload can wait for the SDK connection at startup and drain capture after work stops.",
    source: readinessSample,
  },
] as const;

function HookExamples() {
  const [selected, setSelected] = useState<string>("tools");
  const example = hooks.find(({ value }) => value === selected);
  if (!example) return null;
  return (
    <>
      <SelectField
        label="Task hook example"
        options={hooks}
        value={selected}
        onValueChange={setSelected}
      />
      <p>{example.description}</p>
      <SetupSnippet
        key={selected}
        label={example.label.toLowerCase()}
        source={example.source}
        language="python"
      />
    </>
  );
}
