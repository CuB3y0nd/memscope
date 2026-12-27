import type { Locator, Page } from "@playwright/test";
import { z } from "zod";

/** Select the visible option from a Radix control rendered in a portal. */
export async function chooseOption(trigger: Locator, name: string) {
  await trigger.click();
  await trigger.page().getByRole("option", { name, exact: true }).click();
}

/** Read an exact event identity from a shared Journal fixture. */
export const eventFixture = z.object({ event_id: z.uuid() });
/** Read the task identity associated with a shared Journal fixture. */
export const runFixture = z.object({ run_id: z.uuid() });
/** Backend Adapter registered by the disposable Journal runner. */
export const source = "contract-source";
/** Execution Hook registered by the disposable Journal runner. */
export const execution = "task-source";

/** Read the disposable Journal URL and token supplied by its runner. */
export function credentials() {
  const baseUrl = process.env["MEMSCOPE_URL"];
  const token = process.env["MEMSCOPE_READ_TOKEN"];
  if (!baseUrl || !token)
    throw new Error("Run the browser suite with ./scripts/check browser");
  return { baseUrl, token };
}

/** Open recorded activity with an optional authorized Inspector selection. */
export function url(
  kind?: "memory" | "event" | "run" | "check",
  id?: string,
  registeredSource?: string,
) {
  const args = new URLSearchParams({ view: "activity" });
  if (kind && id) {
    args.set("kind", kind);
    args.set("id", id);
  }
  if (registeredSource) args.set("source", registeredSource);
  return `${credentials().baseUrl}/workbench?${args.toString()}`;
}

/** Open an authenticated browser session using the Journal access form. */
export async function signIn(page: Page, token = credentials().token) {
  await page.getByLabel("Workbench access token").fill(token);
  await page.getByRole("button", { name: "Open Workbench" }).click();
}

/** Locate the mounted Inspector for the current Workbench view. */
export function inspector(page: Page) {
  return page.getByRole("complementary", { name: "Evidence Inspector" });
}

/** Published task completion question for controls that substitute one read. */
export const completionDefinition = {
  preset: "task_completion",
  statement: "Did the task reach a completed outcome?",
  question: { kind: "preset" },
  investigation: { trigger: "manual", initial_evidence: [] },
  attestation_allowed: false,
  empty_reference_allowed: false,
  fact_supply_verified: false,
};

/** Trigger the real SSE listener after updating controlled Journal responses. */
export async function enableChangeNotice(page: Page) {
  await page.addInitScript(() => {
    const BrowserEventSource = window.EventSource;
    // Use the production listener with a controlled change notice. The
    // PostgreSQL acceptance checks the commit notification separately.
    window.EventSource = class extends BrowserEventSource {
      private readonly notify = () => {
        this.dispatchEvent(new Event("changed"));
      };

      constructor(url: string | URL, options?: EventSourceInit) {
        super(url, options);
        if (url === "/v1/updates") {
          window.addEventListener("journal-commit", this.notify);
        }
      }

      override close() {
        window.removeEventListener("journal-commit", this.notify);
        super.close();
      }
    };
  });
}
