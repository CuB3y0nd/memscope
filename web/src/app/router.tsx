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
import { opaqueReference } from "../journal/evidence/references";
import { findingSelection } from "../journal/evidence/finding";
import { journalPosition } from "../journal/evidence/schema";
import { Workspace } from "../workspace/workspace";
import { WorkbenchSession } from "./session";

const workspaceSearch = z.object({
  view: z
    .enum(["overview", "evidence", "verification"])
    .catch("overview")
    .optional(),
  kind: z.enum(["event", "memory", "run", "check"]).optional(),
  source: opaqueReference.optional(),
  finding: findingSelection.optional().catch(undefined),
  id: opaqueReference.optional(),
  // An event reached from a check carries the saved position for its run link.
  // Preserve an invalid link separately from an omitted, live position.
  through: journalPosition.nullable().optional().catch(null),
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
    const result = workspaceSearch.safeParse(
      search["kind"] === "run" || search["kind"] === "event"
        ? search
        : { ...search, through: undefined },
    );
    return result.success ? result.data : {};
  },
  component: Workspace,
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
    workspaceRoute,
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
