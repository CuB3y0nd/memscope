import type { OperationWrites } from "../../../journal/evidence/event";
import { capturedMemory } from "../../../journal/evidence/references";
import { Unknown } from "../../../ui/status";
import { EvidenceLink } from "../../links";

/** Link exact observed versions, retaining unavailable bodies and bounded results. */
export function VersionLinks({
  versions,
  truncated,
}: {
  versions: OperationWrites["writes"];
  truncated: boolean;
}) {
  return (
    <>
      <ul className="reference-list">
        {versions.map((version) => (
          <li key={version.version_id}>
            <p className="line-clamp-3 wrap-anywhere">
              {version.text ?? "Content is unavailable."}
            </p>
            <EvidenceLink reference={capturedMemory(version.version_id)}>
              Open observed version
            </EvidenceLink>
          </li>
        ))}
      </ul>
      {truncated && (
        <Unknown>Additional versions are outside this result.</Unknown>
      )}
    </>
  );
}
