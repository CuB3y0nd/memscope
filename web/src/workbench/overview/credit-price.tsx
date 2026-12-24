import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { useState } from "react";
import { z } from "zod";

const key = "memscope.codex-credit-price";
const purchase = z.strictObject({
  credits: z.int().positive(),
  usd: z.number().positive(),
});

/** One purchase used as a local conversion reference. */
export type CreditPrice = z.infer<typeof purchase>;

/** Load this browser's optional Codex conversion reference. */
export function loadCreditPrice(): CreditPrice | undefined {
  try {
    return purchase.safeParse(JSON.parse(localStorage.getItem(key) ?? "null"))
      .data;
  } catch {
    return undefined;
  }
}

/** Convert only attributable Codex Credits using the entered purchase. */
export function estimatedUsd(credits: string, price: CreditPrice) {
  const cost = Number(credits) * (price.usd / price.credits);
  const fractionDigits = cost > 0 && cost < 0.01 ? 6 : 4;
  return cost > 0 && cost < 0.000001
    ? "<$0.000001"
    : cost.toLocaleString(undefined, {
        style: "currency",
        currency: "USD",
        currencyDisplay: "narrowSymbol",
        maximumFractionDigits: fractionDigits,
        roundingMode: "trunc",
      });
}

/** Edit a display-only conversion without modifying the dispatch budget. */
export function CreditPriceDialog({
  price,
  change,
}: {
  price: CreditPrice | undefined;
  change: (value: CreditPrice | undefined) => void;
}) {
  const [open, setOpen] = useState(false);

  function save(value: CreditPrice | undefined) {
    try {
      if (value) localStorage.setItem(key, JSON.stringify(value));
      else localStorage.removeItem(key);
    } catch {
      // The current view can still estimate amounts when storage is blocked.
    }
    change(value);
    setOpen(false);
  }

  return (
    <Dialog.Root open={open} onOpenChange={setOpen}>
      <Dialog.Trigger asChild>
        <button type="button" className="button quiet">
          {price ? "Edit USD rate" : "Set USD rate"}
        </button>
      </Dialog.Trigger>
      <Dialog.Portal>
        <Dialog.Overlay className="sheet-overlay" />
        <Dialog.Content className="detail-dialog">
          <header className="sheet-heading">
            <Dialog.Title className="text-lg">Codex Credit Price</Dialog.Title>
            <Dialog.Close asChild>
              <button
                type="button"
                className="button quiet icon-button"
                aria-label="Close Codex credit price"
              >
                <X size={18} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>
          <form
            className="section-body detail-stack"
            onSubmit={(event) => {
              event.preventDefault();
              const fields = new FormData(event.currentTarget);
              const value = purchase.safeParse({
                credits: Number(fields.get("credits")),
                usd: Number(fields.get("usd")),
              });
              if (value.success) save(value.data);
            }}
          >
            <Dialog.Description className="text-sm text-muted">
              Enter the price of a Credit purchase in USD. The estimate uses
              this rate in this browser.
            </Dialog.Description>
            <label className="field">
              Credits Purchased
              <input
                type="number"
                name="credits"
                min="1"
                max={Number.MAX_SAFE_INTEGER}
                step="1"
                inputMode="numeric"
                defaultValue={price?.credits}
                required
              />
            </label>
            <label className="field">
              Amount Paid (USD)
              <input
                type="number"
                name="usd"
                min="0.01"
                step="0.01"
                inputMode="decimal"
                defaultValue={price?.usd}
                required
              />
            </label>
            <div className="flex flex-wrap gap-2">
              <button type="submit" className="button primary">
                Save rate
              </button>
              {price && (
                <button
                  type="button"
                  className="button quiet"
                  onClick={() => {
                    save(undefined);
                  }}
                >
                  Remove rate
                </button>
              )}
            </div>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
