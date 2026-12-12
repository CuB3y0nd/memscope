import { afterEach, describe, expect, it, vi } from "vitest";
import {
  contentSummaries,
  readContentPart,
} from "../../../src/journal/evidence/content";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("recorded content", () => {
  it("distinguishes partial attachment summaries from inconsistent complete claims", () => {
    const summary = {
      field: "model_request",
      status: "partial",
      byte_length: "29",
      chunks: 2,
      received: 1,
    };
    expect(contentSummaries.parse([summary])).toEqual([summary]);
    expect(
      contentSummaries.safeParse([{ ...summary, status: "available" }]).success,
    ).toBe(false);
    expect(contentSummaries.safeParse([summary, summary]).success).toBe(false);
  });

  it.each(["model_request", "tool_output"] as const)(
    "reconstructs original UTF-8 text from the owning %s field",
    async (field) => {
      const text = "exact <memory> ✅ \n";
      const fetcher = vi
        .fn<typeof fetch>()
        .mockResolvedValue(new Response(JSON.stringify({ index: 1, text })));
      vi.stubGlobal("fetch", fetcher);
      const signal = new AbortController().signal;
      await expect(
        readContentPart("source", "event", field, 1, signal),
      ).resolves.toBe(text);
      expect(fetcher).toHaveBeenCalledWith(
        `/v1/events/source/event/content/${field}/1`,
        { credentials: "same-origin", cache: "no-store", signal },
      );
    },
  );

  it("rejects a chunk receipt for the wrong index", async () => {
    const fetcher = vi
      .fn<typeof fetch>()
      .mockResolvedValue(
        new Response(JSON.stringify({ index: 0, text: "wrong part" })),
      );
    vi.stubGlobal("fetch", fetcher);
    await expect(
      readContentPart(
        "source",
        "event",
        "model_request",
        1,
        new AbortController().signal,
      ),
    ).rejects.toThrow("wrong part");
  });
});
