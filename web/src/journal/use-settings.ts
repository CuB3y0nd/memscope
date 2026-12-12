import { useQuery } from "@tanstack/react-query";
import { readJournal } from "./client";
import { settings } from "./settings";

/** Withhold previous capabilities immediately after a denied refresh. */
export function useSettings() {
  const capabilities = useQuery({
    queryKey: ["settings"],
    queryFn: ({ signal }) => readJournal("settings", settings, signal),
  });
  return {
    capabilities,
    deployment: capabilities.isSuccess ? capabilities.data : undefined,
  };
}
