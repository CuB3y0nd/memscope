import { Link } from "@tanstack/react-router";
import { Home, Layers3, Settings, ShieldCheck } from "lucide-react";

/** Workbench destinations available in every signed-in view. */
export function WorkbenchNavigation() {
  return (
    <>
      <span className="product-brand">
        <Layers3 size={20} strokeWidth={2.2} aria-hidden="true" />
        MemScope
      </span>
      <nav aria-label="Workbench" className="product-nav">
        <Link to="/workbench" search={{}}>
          <Home size={16} aria-hidden="true" /> Overview
        </Link>
        <Link to="/checks" search={{}}>
          <ShieldCheck size={16} aria-hidden="true" /> Checks
        </Link>
        <Link to="/setup">
          <Settings size={16} aria-hidden="true" /> Setup
        </Link>
      </nav>
    </>
  );
}
