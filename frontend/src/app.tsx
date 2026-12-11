import { lazy } from "react";
import { createBrowserRouter, RouterProvider } from "react-router-dom";

import { AppShell } from "@/components/layout/app-shell";
import { NotFoundPage } from "@/pages/not-found-page";
import { QueuePage } from "@/pages/queue-page";
import { RouteErrorPage } from "@/pages/route-error-page";

const AuditPage = lazy(() =>
  import("@/pages/audit-page").then((module) => ({ default: module.AuditPage })),
);
const CasePage = lazy(() =>
  import("@/pages/case-page").then((module) => ({ default: module.CasePage })),
);
const LearningPage = lazy(() =>
  import("@/pages/learning-page").then((module) => ({ default: module.LearningPage })),
);
const PlanPage = lazy(() =>
  import("@/pages/plan-page").then((module) => ({ default: module.PlanPage })),
);
const PlansPage = lazy(() =>
  import("@/pages/plans-page").then((module) => ({ default: module.PlansPage })),
);
const ScenariosPage = lazy(() =>
  import("@/pages/scenarios-page").then((module) => ({ default: module.ScenariosPage })),
);

const router = createBrowserRouter([
  {
    element: <AppShell />,
    errorElement: <RouteErrorPage />,
    children: [
      { index: true, element: <QueuePage /> },
      { path: "cases/:caseId", element: <CasePage /> },
      { path: "plans", element: <PlansPage /> },
      { path: "plans/:planId", element: <PlanPage /> },
      { path: "learning", element: <LearningPage /> },
      { path: "audit", element: <AuditPage /> },
      { path: "scenarios", element: <ScenariosPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
]);

export function App() {
  return <RouterProvider router={router} />;
}
