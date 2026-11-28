import type { ComponentType } from "react";
import { createBrowserRouter } from "react-router";
import { FullScreenLoader, RequireAuth, RequirePermission } from "@/auth/guards";
import { AppShell } from "@/layout/AppShell";
import { DashboardPage } from "@/pages/DashboardPage";
import { LoginPage } from "@/pages/LoginPage";
import { NotFoundPage } from "@/pages/StatusPages";

/** Admin-only pages load on first visit, keeping the cashier's first load small. */
const guarded = (permission: string, load: () => Promise<{ Page: ComponentType }>) => ({
  lazy: async () => {
    const { Page } = await load();
    return {
      element: (
        <RequirePermission permission={permission}>
          <Page />
        </RequirePermission>
      ),
    };
  },
});

export const router = createBrowserRouter([
  { path: "/login", element: <LoginPage /> },
  {
    element: (
      <RequireAuth>
        <AppShell />
      </RequireAuth>
    ),
    hydrateFallbackElement: <FullScreenLoader />,
    children: [
      { index: true, element: <DashboardPage /> },
      {
        path: "users",
        ...guarded("users.manage", () =>
          import("@/pages/users/UsersPage").then((m) => ({ Page: m.UsersPage })),
        ),
      },
      {
        path: "roles",
        ...guarded("users.manage", () =>
          import("@/pages/roles/RolesPage").then((m) => ({ Page: m.RolesPage })),
        ),
      },
      {
        path: "audit",
        ...guarded("audit.view", () =>
          import("@/pages/audit/AuditPage").then((m) => ({ Page: m.AuditPage })),
        ),
      },
    ],
  },
  { path: "*", element: <NotFoundPage /> },
]);
