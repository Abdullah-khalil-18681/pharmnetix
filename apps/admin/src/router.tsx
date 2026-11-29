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
        path: "pos",
        ...guarded("pos.sell", () =>
          import("@/pages/pos/CounterPage").then((m) => ({ Page: m.CounterPage })),
        ),
      },
      {
        path: "pos/sales",
        ...guarded("pos.sell", () =>
          import("@/pages/pos/SalesPage").then((m) => ({ Page: m.SalesPage })),
        ),
      },
      {
        path: "products",
        lazy: async () => {
          const { ProductsPage } = await import("@/pages/products/ProductsPage");
          return { element: <ProductsPage /> };
        },
      },
      {
        path: "suppliers",
        ...guarded("suppliers.manage", () =>
          import("@/pages/suppliers/SuppliersPage").then((m) => ({ Page: m.SuppliersPage })),
        ),
      },
      {
        path: "invoices",
        ...guarded("invoices.capture", () =>
          import("@/pages/invoices/InvoicesPage").then((m) => ({ Page: m.InvoicesPage })),
        ),
      },
      {
        path: "invoices/new",
        ...guarded("invoices.capture", () =>
          import("@/pages/invoices/CapturePage").then((m) => ({ Page: m.CapturePage })),
        ),
      },
      {
        path: "invoices/:id",
        ...guarded("invoices.capture", () =>
          import("@/pages/invoices/ReviewPage").then((m) => ({ Page: m.ReviewPage })),
        ),
      },
      {
        path: "inventory",
        lazy: async () => {
          const { StockPage } = await import("@/pages/inventory/StockPage");
          return { element: <StockPage /> };
        },
      },
      {
        path: "inventory/counts",
        ...guarded("stock.adjust", () =>
          import("@/pages/inventory/CountsPage").then((m) => ({ Page: m.CountsPage })),
        ),
      },
      {
        path: "inventory/ledger",
        ...guarded("stock.adjust", () =>
          import("@/pages/inventory/LedgerPage").then((m) => ({ Page: m.LedgerPage })),
        ),
      },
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
        path: "settings",
        ...guarded("settings.manage", () =>
          import("@/pages/settings/SettingsPage").then((m) => ({ Page: m.SettingsPage })),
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
