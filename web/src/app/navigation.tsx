import { Link } from "@tanstack/react-router";
import { Activity, Flag, Home, Layers3, Settings, Zap } from "lucide-react";

/** Workbench destinations available in every signed-in view. */
export function WorkbenchNavigation() {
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
        <Link to="/traces" search={{}}>
          <Activity size={16} aria-hidden="true" /> Traces
        </Link>
        <Link to="/checks" search={{}}>
          <Zap size={16} aria-hidden="true" /> Trigger
        </Link>
        <Link to="/setup">
          <Settings size={16} aria-hidden="true" /> Setup
        </Link>
      </nav>
    </>
  );
}
