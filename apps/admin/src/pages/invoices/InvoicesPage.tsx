import { unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  cn,
  EmptyState,
  listContainer,
  listItem,
  PageHeader,
  rowClass,
  Skeleton,
  Table,
  TD,
  TH,
  THead,
} from "@pharmnetix/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Camera, FileScan, Flag, LoaderCircle } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api } from "@/lib/api";
import { formatDateTime, formatPKR, formatRelative } from "@/lib/format";
import { INVOICE_STATUS } from "@/lib/invoices";

const TABS = [
  { value: "needs_review", label: "Needs review" },
  { value: "processing", label: "Reading" },
  { value: "confirmed", label: "Confirmed" },
  { value: "rejected", label: "Rejected" },
  { value: "", label: "All" },
] as const;
type Tab = (typeof TABS)[number]["value"];

export function InvoicesPage() {
  const navigate = useNavigate();
  const [tab, setTab] = useState<Tab>("needs_review");
  const { data, isLoading } = useQuery({
    queryKey: ["invoices", tab],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/invoices", {
          params: { query: { status: tab || undefined, limit: 50 } },
        }),
      ),
    placeholderData: keepPreviousData,
    // Keep the list live while invoices are being read in the background.
    refetchInterval: (q) =>
      q.state.data?.items.some((i) => i.status === "processing") ? 3000 : false,
  });
  const items = data?.items ?? [];

  return (
    <>
      <PageHeader
        icon={FileScan}
        title="Supplier invoices"
        description="Photograph an invoice; PharmNetix reads it, and a pharmacist checks it before stock changes."
        actions={
          <Button icon={Camera} onClick={() => navigate("/invoices/new")}>
            Capture invoice
          </Button>
        }
      />

      <div className="glass-inset mb-4 inline-flex gap-1 rounded-xl p-1">
        {TABS.map((t) => (
          <button
            key={t.value || "all"}
            onClick={() => setTab(t.value)}
            className={cn(
              "relative h-8 rounded-lg px-3 text-[13px] font-medium transition-colors",
              tab === t.value ? "text-slate-900" : "text-slate-500 hover:text-slate-800",
            )}
          >
            {tab === t.value && (
              <motion.span
                layoutId="invoice-tab"
                className="absolute inset-0 rounded-lg bg-white/90 shadow-[0_2px_8px_-3px_rgb(15_23_42/0.2)]"
                transition={{ type: "spring", stiffness: 500, damping: 38 }}
              />
            )}
            <span className="relative">{t.label}</span>
          </button>
        ))}
      </div>

      <Table>
        <THead>
          <tr>
            <TH>Invoice</TH>
            <TH>Supplier</TH>
            <TH className="text-right">Total</TH>
            <TH>Lines</TH>
            <TH>Status</TH>
            <TH>Captured</TH>
          </tr>
        </THead>
        {isLoading ? (
          <tbody>
            {Array.from({ length: 4 }, (_, i) => (
              <tr key={i} className={rowClass}>
                <TD colSpan={6}>
                  <Skeleton className="h-9 w-full" />
                </TD>
              </tr>
            ))}
          </tbody>
        ) : (
          <motion.tbody key={tab} variants={listContainer} initial="hidden" animate="show">
            {items.map((inv) => {
              const status = INVOICE_STATUS[inv.status];
              return (
                <motion.tr
                  key={inv.id}
                  variants={listItem}
                  className={`${rowClass} cursor-pointer`}
                  onClick={() => navigate(`/invoices/${inv.id}`)}
                >
                  <TD>
                    <p className="font-medium text-slate-900">
                      {inv.invoice_number ? `No. ${inv.invoice_number}` : `Invoice #${inv.id}`}
                    </p>
                    <p className="text-[12px] text-slate-500">
                      {inv.invoice_date ?? "date not read"} · {inv.page_count}{" "}
                      {inv.page_count === 1 ? "page" : "pages"}
                    </p>
                  </TD>
                  <TD className="text-slate-700">{inv.supplier_name ?? "—"}</TD>
                  <TD className="text-right tabular-nums">{formatPKR(inv.total)}</TD>
                  <TD>
                    <span className="tabular-nums text-slate-700">{inv.line_count}</span>
                    {inv.flagged_lines > 0 && (
                      <Badge tone="warning" icon={Flag} className="ml-2">
                        {inv.flagged_lines} to check
                      </Badge>
                    )}
                  </TD>
                  <TD>
                    {status && (
                      <Badge
                        tone={status.tone}
                        icon={inv.status === "processing" ? LoaderCircle : undefined}
                      >
                        {status.label}
                      </Badge>
                    )}
                  </TD>
                  <TD
                    className="text-[13px] text-slate-500"
                    title={formatDateTime(inv.uploaded_at)}
                  >
                    {formatRelative(inv.uploaded_at)}
                    {inv.uploaded_by && (
                      <p className="text-[12px] text-slate-400">{inv.uploaded_by}</p>
                    )}
                  </TD>
                </motion.tr>
              );
            })}
          </motion.tbody>
        )}
      </Table>
      {!isLoading && items.length === 0 && (
        <EmptyState
          icon={FileScan}
          title={tab === "needs_review" ? "Nothing waiting for review" : "No invoices here"}
        >
          When a delivery arrives, tap Capture invoice and photograph each page.
        </EmptyState>
      )}
    </>
  );
}
