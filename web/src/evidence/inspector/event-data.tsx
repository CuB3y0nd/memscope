import type { Event } from "../../journal/evidence/event";
import { DetailDialog } from "../../ui/detail-dialog";
import { Loading, ReadError } from "../../ui/status";
import { useObservation } from "../observation";
import { RecordViewer } from "./record-viewer";

function EventFields({ event }: { event: Event }) {
  const { observation } = event;
  return (
    <div className="detail-stack">
      <dl className="details event-correlation">
        <div>
          <dt>Event ID</dt>
          <dd>{observation.event_id}</dd>
        </div>
        {observation.operation_id && (
          <div>
            <dt>Operation ID</dt>
            <dd>{observation.operation_id}</dd>
          </div>
        )}
      </dl>
      <RecordViewer value={observation.payload} />
    </div>
  );
}

function CapturedEventFields({ source, id }: { source: string; id: string }) {
  const event = useObservation(source, id);
  if (event.isPending) return <Loading>Reading the capture event…</Loading>;
  if (event.isError) return <ReadError error={event.error} />;
  return <EventFields event={event.data} />;
}

/** Inspect an exact timeline event's captured payload on demand. */
export function EventData({
  record,
}: {
  record: Event | { source: string; id: string };
}) {
  return (
    <DetailDialog title="Event Data" action="Event Data">
      {"observation" in record ? (
        <EventFields event={record} />
      ) : (
        <CapturedEventFields source={record.source} id={record.id} />
      )}
    </DetailDialog>
  );
}
