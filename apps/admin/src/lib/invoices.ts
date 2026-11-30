import { ApiError, toApiError, type Schemas } from "@pharmnetix/api-client";
import {
  Calculator,
  CalendarX,
  CircleHelp,
  PackageSearch,
  Sparkles,
  TrendingUp,
  TriangleAlert,
  type LucideIcon,
} from "lucide-react";

export type InvoiceOut = Schemas["InvoiceOut"];
export type InvoiceLine = Schemas["LineOut"];
export type InvoiceSummary = Schemas["InvoiceSummaryOut"];

type Tone = "neutral" | "brand" | "success" | "warning" | "danger" | "info";

/** What each line flag means, in the pharmacist's words (never colour alone). */
export const FLAGS: Record<string, { label: string; tone: Tone; icon: LucideIcon }> = {
  no_product: { label: "Choose product", tone: "danger", icon: PackageSearch },
  low_match: { label: "Check product", tone: "warning", icon: CircleHelp },
  missing_batch: { label: "No batch", tone: "danger", icon: TriangleAlert },
  missing_expiry: { label: "No expiry", tone: "danger", icon: TriangleAlert },
  expired: { label: "Expired", tone: "danger", icon: CalendarX },
  missing_quantity: { label: "No quantity", tone: "danger", icon: TriangleAlert },
  missing_rate: { label: "No rate", tone: "danger", icon: TriangleAlert },
  qty_rate_amount_mismatch: { label: "Qty × rate ≠ amount", tone: "warning", icon: Calculator },
  expiry_corrected: { label: "Expiry auto-corrected", tone: "info", icon: Sparkles },
  qty_inferred: { label: "Quantity worked out: check", tone: "warning", icon: Calculator },
  price_change: { label: "Price changed", tone: "warning", icon: TrendingUp },
};

export const INVOICE_STATUS: Record<string, { label: string; tone: Tone }> = {
  draft: { label: "Draft", tone: "neutral" },
  processing: { label: "Reading…", tone: "info" },
  needs_review: { label: "Needs review", tone: "warning" },
  confirmed: { label: "Confirmed", tone: "success" },
  rejected: { label: "Rejected", tone: "neutral" },
};

export const pageImageUrl = (invoiceId: number, pageNo: number) =>
  `/api/v1/invoices/${invoiceId}/pages/${pageNo}/image`;

/** Multipart upload of the captured pages (the typed client is JSON-oriented). */
export async function uploadInvoice(pages: Blob[]): Promise<InvoiceOut> {
  const body = new FormData();
  pages.forEach((blob, i) => body.append("files", blob, `page-${i + 1}.jpg`));
  let res: Response;
  try {
    res = await fetch("/api/v1/invoices", { method: "POST", body, credentials: "include" });
  } catch {
    throw new ApiError(0, "network_error", "Could not reach the server. Please try again.");
  }
  const json: unknown = await res.json().catch(() => null);
  if (!res.ok) throw toApiError(res.status, json);
  return json as InvoiceOut;
}

export type MatchCandidate = { product_id: number; label: string; score: number };

/** The closest catalogue products the server found for an invoice line (best first). */
export function matchCandidates(extracted: unknown): MatchCandidate[] {
  const list = (extracted as { candidates?: unknown } | null)?.candidates;
  if (!Array.isArray(list)) return [];
  return list.filter(
    (c): c is MatchCandidate =>
      typeof c === "object" && c !== null && typeof (c as MatchCandidate).product_id === "number",
  );
}

export function scoreTone(score: number): "success" | "warning" | "danger" {
  return score >= 0.85 ? "success" : score >= 0.6 ? "warning" : "danger";
}
