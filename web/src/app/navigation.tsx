import { Link, useLocation } from "@tanstack/react-router";
import {
  CircleAlert,
  LayoutGrid,
  Layers3,
  ListTree,
  Settings,
  Workflow,
} from "lucide-react";
import { readWorkbenchSearch } from "../workbench/location";

/** Workbench destinations available in every signed-in view. */
export function WorkbenchNavigation() {
  const { pathname, search } = useLocation();
  const legacyTrace =
    pathname === "/workbench" &&
    readWorkbenchSearch(search).view === "activity";
  return (
    <>
      <span className="product-brand">
        <Layers3 size={20} aria-hidden="true" />
        MemScope
      </span>
      <nav aria-label="Workbench" className="product-nav">
        <Link
          to="/workbench"
          search={{}}
          activeOptions={{ exact: true, includeSearch: legacyTrace }}
        >
          <LayoutGrid aria-hidden="true" /> Overview
        </Link>
        <Link to="/findings" search={{}}>
          <CircleAlert aria-hidden="true" /> Findings
        </Link>
        <Link
          to="/traces"
          search={{}}
          aria-current={legacyTrace ? "page" : undefined}
        >
          <ListTree aria-hidden="true" /> Traces
        </Link>
        <Link to="/checks" search={{}}>
          <Workflow aria-hidden="true" /> Trigger
        </Link>
        <Link to="/settings">
          <Settings aria-hidden="true" /> Settings
        </Link>
      </nav>
    </>
  );
}
