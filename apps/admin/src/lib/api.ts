import { ApiError, createApi, type Schemas } from "@pharmnetix/api-client";
import { QueryClient } from "@tanstack/react-query";

/** Fired when any API call answers 401: the session ended (idle timeout, sign-out elsewhere). */
export const sessionEvents = new EventTarget();

export const api = createApi({
  onUnauthorized: () => sessionEvents.dispatchEvent(new Event("expired")),
});

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 30_000,
      refetchOnWindowFocus: false,
      // Don't retry client errors (401/403/404/422); retry network/server errors once.
      retry: (count, error) =>
        !(error instanceof ApiError && error.status >= 400 && error.status < 500) && count < 1,
    },
  },
});

export type Me = Schemas["MeOut"];
export type UserOut = Schemas["UserOut"];
export type RoleOut = Schemas["RoleOut"];
export type PermissionOut = Schemas["PermissionOut"];
export type AuditOut = Schemas["AuditOut"];
export type AuditPage = Schemas["Page_AuditOut_"];
export type ProductOut = Schemas["ProductOut"];
export type ProductPage = Schemas["Page_ProductOut_"];
export type CategoryOut = Schemas["CategoryOut"];
export type SupplierOut = Schemas["SupplierOut"];
export type SettingOut = Schemas["SettingOut"];
export type ImportReport = Schemas["ImportReport"];
export type InfoOut = Schemas["InfoOut"];
export type PriceChangeOut = Schemas["PriceChangeOut"];
export type StockRow = Schemas["StockRow"];
export type BatchOut = Schemas["BatchOut"];
export type MovementOut = Schemas["MovementOut"];
export type CountOut = Schemas["CountOut"];
export type CountDetailOut = Schemas["CountDetailOut"];
export type AlertsOut = Schemas["AlertsOut"];
