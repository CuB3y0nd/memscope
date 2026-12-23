import { Link, useLocation } from "@tanstack/react-router";
import { Activity, Flag, Home, Layers3, Settings, Zap } from "lucide-react";
import { readWorkbenchSearch, traceView } from "../workbench/location";

/** Workbench destinations available in every signed-in view. */
export function WorkbenchNavigation() {
  const { pathname, search } = useLocation();
  const selection = readWorkbenchSearch(search);
  const onTraces =
    pathname === "/traces" ||
    (pathname === "/workbench" && selection.view === "activity");
  const selected = traceView(selection);
  return (
    <>
      <span className="product-brand">
        <Layers3 size={20} strokeWidth={2.2} aria-hidden="true" />
        MemScope
      </span>
      <nav aria-label="Workbench" className="product-nav">
        <Link to="/workbench" search={{}} activeOptions={{ exact: true }}>
          <Home size={16} aria-hidden="true" /> Overview
        </Link>
        <Link to="/findings" search={{}}>
          <Flag size={16} aria-hidden="true" /> Findings
        </Link>
        <Link
          to="/traces"
          search={{}}
          data-section={onTraces ? "current" : undefined}
        >
          <Activity size={16} aria-hidden="true" /> Traces
        </Link>
        {onTraces && (
          <div
            className="trace-destinations"
            role="group"
            aria-label="Trace views"
          >
            <Link
              to="/traces"
              search={{ trace: "tasks" }}
              activeOptions={{ includeSearch: true }}
              aria-current={selected === "tasks" ? "page" : undefined}
            >
              Tasks
            </Link>
            <Link
              to="/traces"
              search={{ trace: "memory" }}
              activeOptions={{ includeSearch: true }}
              aria-current={selected === "memory" ? "page" : undefined}
            >
              Memory activity
            </Link>
          </div>
        )}
        <Link to="/checks" search={{}}>
          <Zap size={16} aria-hidden="true" /> Trigger
        </Link>
        <div className="utility-nav">
          <Link to="/settings">
            <Settings size={16} aria-hidden="true" /> Settings
          </Link>
        </div>
      </nav>
    </>
  );
}
