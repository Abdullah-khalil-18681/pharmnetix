import {
  ClipboardCheck,
  Globe,
  PackageMinus,
  PackagePlus,
  ShoppingCart,
  SlidersHorizontal,
  Trash2,
  Truck,
  Undo2,
  type LucideIcon,
} from "lucide-react";
import { unwrap, type Schemas } from "@pharmnetix/api-client";
import { api } from "./api";

type Tone = "neutral" | "brand" | "success" | "warning" | "danger" | "info";
export type ExpiryStatus = Schemas["BatchOut"]["expiry_status"];
export type MovementType = Schemas["MovementOut"]["type"];

export const MOVEMENTS: Record<string, { label: string; icon: LucideIcon; tone: Tone }> = {
  opening_balance: { label: "Opening stock", icon: PackagePlus, tone: "brand" },
  purchase_in: { label: "Purchase", icon: Truck, tone: "success" },
  counter_sale: { label: "Counter sale", icon: ShoppingCart, tone: "info" },
  online_sale: { label: "Online sale", icon: Globe, tone: "info" },
  customer_return: { label: "Customer return", icon: Undo2, tone: "neutral" },
  supplier_return: { label: "Return to supplier", icon: PackageMinus, tone: "warning" },
  write_off: { label: "Write-off", icon: Trash2, tone: "danger" },
  adjustment: { label: "Adjustment", icon: SlidersHorizontal, tone: "warning" },
  count_correction: { label: "Count correction", icon: ClipboardCheck, tone: "warning" },
};

const expiryDate = new Intl.DateTimeFormat("en-PK", {
  day: "numeric",
  month: "short",
  year: "numeric",
});

export function formatExpiry(iso: string | null | undefined): string {
  return iso ? expiryDate.format(new Date(`${iso}T00:00:00`)) : "—";
}

/** Badge tone + label for a batch's expiry. Text always states it (never colour alone). */
export function expiryBadge(
  status: ExpiryStatus,
  days: number | null | undefined,
): { tone: Tone; label: string } | null {
  switch (status) {
    case "expired":
      return { tone: "danger", label: "Expired" };
    case "urgent":
      return { tone: "danger", label: `${days} days left` };
    case "soon":
      return { tone: "warning", label: `${days} days left` };
    case "watch":
      return { tone: "info", label: `${days} days left` };
    default:
      return null;
  }
}

export const COUNT_STATUS: Record<string, { label: string; tone: Tone }> = {
  open: { label: "Counting", tone: "info" },
  submitted: { label: "Awaiting approval", tone: "warning" },
  approved: { label: "Approved", tone: "success" },
  cancelled: { label: "Cancelled", tone: "neutral" },
};

export const alertsQuery = {
  queryKey: ["inventory-alerts"],
  queryFn: () => unwrap(api.GET("/api/v1/inventory/alerts")),
};
