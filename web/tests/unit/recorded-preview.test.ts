import { expect, test, vi } from "vitest";
import { createPlayback } from "../../demo/playback.ts";
import { replayCases } from "../../demo/scenarios.ts";

function receiptMs(received: string) {
  return Date.parse(received.replace(" ", "T") + "Z");
}

test("changing playback speed continues from the same recorded position", () => {
  const now = vi.spyOn(performance, "now").mockReturnValue(1000);
  try {
    const run = createPlayback(replayCases.cedar);
    now.mockReturnValue(2000);
    expect(run.elapsed()).toBe(1000);
    run.setRate(2.5);
    expect(run.elapsed()).toBe(1000);

    now.mockReturnValue(2400);
    expect(run.elapsed()).toBe(2000);
    run.setRate(1.5);
    now.mockReturnValue(2800);
    expect(run.elapsed()).toBe(2600);
    run.setRate(1);
    now.mockReturnValue(3000);
    expect(run.elapsed()).toBe(2800);
  } finally {
    now.mockRestore();
  }
});

test.each(Object.values(replayCases))(
  "$title keeps the original reply and check intervals at 1×",
  (scenario) => {
    const run = createPlayback(scenario);
    const start = scenario.events[0];
    const first = scenario.turns[0];
    const checked = scenario.checks[0];
    if (!start || !first || !checked) throw new Error("Expected a recording");
    const index = new Map(
      scenario.events.map((event) => [
        event.position,
        receiptMs(event.received_at),
      ]),
    );
    expect(run.status(0).rate).toBe(1);
    for (const event of scenario.events) {
      expect(run.due(event.position)).toBe(
        receiptMs(event.received_at) - receiptMs(start.received_at),
      );
    }
    const input = index.get(first.input);
    const result = index.get(first.result);
    if (input === undefined || result === undefined)
      throw new Error("Expected the first reply's receipts");
    expect(run.due(first.result) - run.due(first.input)).toBe(result - input);
    expect(run.status(run.due(first.result) - 1).turns).toEqual([
      { role: "user", text: first.prompt },
    ]);
    expect(run.status(run.due(first.result)).turns[1]).toEqual({
      role: "assistant",
      html: first.html,
    });
    expect(run.due(checked.check_id)).toBe(
      Date.parse(checked.checked_at) - receiptMs(start.received_at),
    );
  },
);

test.each(Object.values(replayCases))(
  "$title releases the archived recheck receipt and reply after Apply",
  (scenario) => {
    const run = createPlayback(scenario);
    const finding = run.records.find(
      ({ recheck }) => recheck?.state === "verified",
    );
    const comparison = finding?.comparison;
    const timing = finding?.repairTiming;
    if (!finding || !comparison || !timing)
      throw new Error("Expected a recorded repair");
    const end = Math.max(
      ...scenario.turns.map(({ result }) => run.due(result)),
      finding.readyAt,
    );
    const question = scenario.retry.id;
    expect(run.usage(end + 60_000).some(({ recheck }) => recheck)).toBe(false);
    expect(run.retry(question, end + 60_000)).toBe(false);
    expect(run.decide(comparison.reference.id, "approve", end)).toBe(true);
    expect(run.approval(finding, end + timing.commitMs - 1)?.state).toBe(
      "applying",
    );
    expect(run.approval(finding, end + timing.commitMs)?.state).toBe(
      "committed",
    );
    expect(run.approval(finding, end + timing.recheckStartMs)?.state).toBe(
      "rechecking",
    );
    expect(
      run.usage(end + timing.verifiedMs - 1).some(({ recheck }) => recheck),
    ).toBe(false);
    const verifiedAt = end + timing.verifiedMs;
    expect(run.approval(finding, verifiedAt)?.state).toBe("verified");
    expect(run.usage(verifiedAt).some(({ recheck }) => recheck)).toBe(true);
    expect(run.retry(question, verifiedAt)).toBe(true);
    expect(
      run.status(verifiedAt + scenario.retry.elapsedMs - 1).turns.at(-1),
    ).toMatchObject({
      role: "retry_reply",
      state: "running",
    });
    expect(
      run.status(verifiedAt + scenario.retry.elapsedMs + 1000).turns.at(-1),
    ).toMatchObject({
      role: "retry_reply",
      state: "complete",
      html: scenario.retry.html,
    });
  },
);
