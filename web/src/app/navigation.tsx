import { Link, useLocation } from "@tanstack/react-router";
import {
  CircleAlert,
  LayoutGrid,
  Layers3,
  ListTree,
  LogOut,
  Settings,
  Workflow,
} from "lucide-react";
import { lazy, Suspense } from "react";
import { useMediaQuery } from "../ui/use-media-query";
import { readWorkbenchSearch } from "../workbench/location";

type SessionActions = { signingOut: boolean; signOut: () => void };

const MobileNavigation = lazy(() => import("./mobile-navigation"));

/** Show the desktop sidebar or the single mobile menu entry point. */
export function WorkbenchNavigation(actions: SessionActions) {
  const compact = useMediaQuery("(max-width: 760px)");

  if (compact) {
    return (
      <header className="mobile-header">
        <Brand />
        <Suspense fallback={null}>
          <MobileNavigation
            links={(close) => (
              <DestinationLinks {...actions} onNavigate={close} />
            )}
          />
        </Suspense>
      </header>
    );
  }

  return (
    <header className="workbench-sidebar">
      <div className="sidebar-heading">
        <Brand />
      </div>
      <DestinationLinks {...actions} />
    </header>
  );
}

function Brand() {
  return (
    <span className="product-brand">
      <Layers3 size={20} aria-hidden="true" />
      MemScope
    </span>
  );
}

function DestinationLinks({
  signingOut,
  signOut,
  onNavigate,
}: SessionActions & {
  onNavigate?: () => void;
}) {
  const { pathname, search } = useLocation();
  const legacyTrace =
    pathname === "/workbench" &&
    readWorkbenchSearch(search).view === "activity";
  return (
    <nav aria-label="Workbench" className="product-nav">
      <Link
        to="/workbench"
        search={{}}
        activeOptions={{ exact: true, includeSearch: legacyTrace }}
        onClick={onNavigate}
      >
        <LayoutGrid aria-hidden="true" /> Overview
      </Link>
      <Link to="/findings" search={{}} onClick={onNavigate}>
        <CircleAlert aria-hidden="true" /> Findings
      </Link>
      <Link
        to="/traces"
        search={{}}
        aria-current={legacyTrace ? "page" : undefined}
        onClick={onNavigate}
      >
        <ListTree aria-hidden="true" /> Traces
      </Link>
      <Link to="/checks" search={{}} onClick={onNavigate}>
        <Workflow aria-hidden="true" /> Trigger
      </Link>
      <div className="product-nav-utility">
        <Link to="/settings" onClick={onNavigate}>
          <Settings aria-hidden="true" /> Settings
        </Link>
        <button
          type="button"
          disabled={signingOut}
          onClick={() => {
            onNavigate?.();
            signOut();
          }}
        >
          <LogOut aria-hidden="true" /> Sign out
        </button>
      </div>
    </nav>
  );
}
