import * as Tabs from "@radix-ui/react-tabs";
import { useNavigate } from "@tanstack/react-router";
import {
  findingPath,
  type FindingDetail,
} from "../../journal/evidence/finding";
import { findingSection } from "../location";
import { Verification } from "../verification/verification";
import { FindingEvidence } from "./evidence";
import { FindingSummary } from "./summary";

/** Keep a single immutable finding selected across the investigation views. */
export function FindingTabs({
  detail,
  section,
}: {
  detail: FindingDetail;
  section: "summary" | "evidence" | "verification";
}) {
  const navigate = useNavigate({ from: "/findings" });
  const finding = findingPath(detail.finding);
  return (
    <Tabs.Root
      value={section}
      onValueChange={(value) => {
        void navigate({
          to: "/findings",
          search: { view: findingSection.parse(value), finding },
        });
      }}
    >
      <Tabs.List className="tabs" aria-label="Investigation sections">
        <Tabs.Trigger value="summary">Summary</Tabs.Trigger>
        <Tabs.Trigger value="evidence">Evidence</Tabs.Trigger>
        <Tabs.Trigger value="verification">Verification</Tabs.Trigger>
      </Tabs.List>
      <Tabs.Content className="tab-panel" value="summary">
        <FindingSummary detail={detail} />
      </Tabs.Content>
      <Tabs.Content className="tab-panel" value="evidence">
        <FindingEvidence detail={detail} />
      </Tabs.Content>
      <Tabs.Content className="tab-panel" value="verification">
        <Verification finding={finding} subject={detail.finding.subject_kind} />
      </Tabs.Content>
    </Tabs.Root>
  );
}
