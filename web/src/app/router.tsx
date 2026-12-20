import {
  createRootRoute,
  createRoute,
  createRouter,
  defaultParseSearch,
  defaultStringifySearch,
  lazyRouteComponent,
  Navigate,
  Outlet,
} from "@tanstack/react-router";
import { z } from "zod";
import { eventReference } from "../journal/evidence/references";
import { checkReference } from "../journal/evidence/check";
import { readWorkbenchSearch } from "../workbench/location";
import { Workbench } from "../workbench/workbench";
import { WorkbenchSession } from "./session";

const rootRoute = createRootRoute({
  component: App,
  notFoundComponent: () => <Navigate to="/workbench" replace />,
});

const initialRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/",
  component: () => <Navigate to="/workbench" replace />,
});

const workbenchRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/workbench",
  validateSearch: readWorkbenchSearch,
  component: Workbench,
});

const findingsRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/findings",
  validateSearch: readWorkbenchSearch,
  component: () => <Workbench destination="findings" />,
});

const tracesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/traces",
  validateSearch: readWorkbenchSearch,
  component: () => <Workbench destination="traces" />,
});

const setupRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/setup",
  component: lazyRouteComponent(() => import("../setup/entry"), "SetupEntry"),
});

const setupGuideRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/setup/connect",
  component: lazyRouteComponent(
    () => import("../setup/entry"),
    "SetupGuideEntry",
  ),
});

const checksSearch = z.object({
  recording: eventReference.optional().catch(undefined),
  queue: z.boolean().optional().catch(undefined),
  check: checkReference.optional().catch(undefined),
});

const checksRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/checks",
  validateSearch: checksSearch,
  component: lazyRouteComponent(() => import("../checks/checks"), "Checks"),
});

/** Browser routes for investigation, check approvals, and setup. */
export const router = createRouter({
  routeTree: rootRoute.addChildren([
    initialRoute,
    workbenchRoute,
    findingsRoute,
    tracesRoute,
    checksRoute,
    setupRoute,
    setupGuideRoute,
  ]),
  defaultPreload: false,
  parseSearch: (search) => {
    const parsed: Record<string, unknown> = defaultParseSearch(search);
    // Journal positions can exceed the precision of the router's default numeric parser.
    const positions = new URLSearchParams(search).getAll("through");
    if (positions.length > 0)
      parsed["through"] = positions.length === 1 ? positions[0] : null;
    return parsed;
  },
  stringifySearch: ({ through, ...other }: Record<string, unknown>) => {
    const search = defaultStringifySearch(other);
    return typeof through === "string" || through === null
      ? `${search}${search ? "&" : "?"}through=${encodeURIComponent(through ?? "")}`
      : search;
  },
});

declare module "@tanstack/react-router" {
  interface Register {
    router: typeof router;
  }
}

function App() {
  return (
    <WorkbenchSession>
      <Outlet />
    </WorkbenchSession>
  );
}
