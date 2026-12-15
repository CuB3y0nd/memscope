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
import { ruleReference } from "../journal/evidence/check";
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

const rulesSearch = z.object({
  rule: ruleReference.optional().catch(undefined),
});

const rulesRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/rules",
  validateSearch: rulesSearch,
  component: lazyRouteComponent(() => import("../rules/rules"), "Rules"),
});

const ruleEditorRoute = createRoute({
  getParentRoute: () => rootRoute,
  path: "/rules/edit",
  validateSearch: z.object({
    draft: z.uuid().optional().catch(undefined),
    rule: ruleReference.optional().catch(undefined),
  }),
  component: lazyRouteComponent(
    () => import("../rules/editor/page"),
    "RuleEditorPage",
  ),
});

/** Browser routes for investigation, rule approvals, and setup. */
export const router = createRouter({
  routeTree: rootRoute.addChildren([
    initialRoute,
    workbenchRoute,
    rulesRoute,
    ruleEditorRoute,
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
