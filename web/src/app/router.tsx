import {
  createRootRoute,
  createRoute,
  createRouter,
  Link,
  Navigate,
  Outlet,
} from "@tanstack/react-router";
import { Layers3 } from "lucide-react";
import { z } from "zod";
import { opaqueReference } from "../journal/evidence/references";
import { Setup } from "../setup/setup";
import { Workspace } from "../workspace/workspace";
import { WorkbenchSession } from "./session";

const workspaceSearch = z.object({
  view: z
    .enum(["overview", "evidence", "verification"])
    .catch("overview")
    .optional(),
  kind: z.enum(["event", "memory", "run"]).optional(),
  source: opaqueReference.optional(),
  id: opaqueReference.optional(),
});

const rootRoute = createRootRoute({
  component: App,
  notFoundComponent: () => <Navigate to="/workspace" replace />,
});

const initialRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: () => <Navigate to="/workspace" replace />,
});

const workspaceRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/workspace",
  validateSearch: (search: Record<string, unknown>) => {
    const result = workspaceSearch.safeParse(search);
    return result.success ? result.data : {};
  },
  component: Workspace,
});

const setupRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/setup",
  component: Setup,
});

/** Browser routes for the Workbench and its two top-level areas. */
export const router = createRouter({
  routeTree: rootRoute.addChildren([initialRoute, workspaceRoute, setupRoute]),
  defaultPreload: false,
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

function App() {
  return (
    <WorkbenchSession>
      <header className="product-header">
        <span className="product-brand">
          <Layers3 size={20} strokeWidth={2.2} aria-hidden="true" />
          MemScope
        </span>
        <nav aria-label="Workbench" className="product-nav">
          <Link to="/workspace" search={{}}>
            Workspace
          </Link>
          <Link to="/setup">Setup</Link>
        </nav>
      </header>
      <Outlet />
    </WorkbenchSession>
  );
}
