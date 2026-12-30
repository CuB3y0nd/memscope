import { z } from "zod";

const previewUpdate = z.object({
  recording: z.string().nullable(),
  rate: z.number().nullable(),
  revision: z.int().nonnegative(),
});

/** Follow the local recording without reserving a browser connection per tab. */
export function followRecordedPreview(
  signal: AbortSignal,
  refresh: () => void,
  disconnected: (value: boolean) => void,
) {
  const speed = document.getElementById("preview-workbench-speed");
  let previous: z.infer<typeof previewUpdate> | undefined;
  let timer: number | undefined;

  async function poll() {
    try {
      const response = await fetch("/demo/updates", {
        cache: "no-store",
        signal,
      });
      if (!response.ok) throw new Error("Could not read the recording status.");
      const update = previewUpdate.parse(await response.json());
      if (signal.aborted) return;
      if (previous?.recording && previous.recording !== update.recording) {
        window.location.replace("/workbench");
        return;
      }
      if (speed && update.rate !== previous?.rate) {
        speed.textContent =
          update.rate === null ? "" : `Playback ${String(update.rate)}×`;
        speed.hidden = update.rate === null;
      }
      if (
        !previous ||
        update.revision !== previous.revision ||
        update.recording !== previous.recording
      )
        refresh();
      previous = update;
      disconnected(false);
    } catch {
      if (!signal.aborted) disconnected(true);
    }
    if (!signal.aborted) timer = window.setTimeout(() => void poll(), 500);
  }

  signal.addEventListener(
    "abort",
    () => {
      window.clearTimeout(timer);
    },
    { once: true },
  );
  void poll();
}
