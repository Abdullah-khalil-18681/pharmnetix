import { ApiError, unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  cn,
  Dialog,
  Field,
  GlassCard,
  Input,
  Select,
  Textarea,
  toast,
  Tooltip,
} from "@pharmnetix/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Ban,
  CircleAlert,
  CircleCheckBig,
  Copy,
  ListChecks,
  LoaderCircle,
  Plus,
  RefreshCw,
  ScanLine,
  Trash2,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { Popover } from "radix-ui";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { useSession } from "@/auth/context";
import { api } from "@/lib/api";
import { formatDateTime, formatPKR } from "@/lib/format";
import {
  FLAGS,
  INVOICE_STATUS,
  matchCandidates,
  scoreTone,
  type InvoiceLine,
  type InvoiceOut,
} from "@/lib/invoices";
import { useDebounced } from "@/lib/useDebounced";
import { ImageViewer } from "./ImageViewer";

type LinePatch = Partial<{
  description: string;
  batch_no: string | null;
  expiry_text: string | null;
  quantity: number | null;
  bonus: number | null;
  unit: string | null;
  rate: string | null;
  line_total: string | null;
  product_id: number | null;
}>;

export function ReviewPage() {
  const { id } = useParams();
  const invoiceId = Number(id);
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { can } = useSession();
  const key = ["invoice", invoiceId];

  const { data: inv } = useQuery({
    queryKey: key,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/invoices/{invoice_id}", { params: { path: { invoice_id: invoiceId } } }),
      ),
    refetchInterval: (q) => (q.state.data?.status === "processing" ? 2000 : false),
  });

  const refresh = (next?: InvoiceOut) => {
    if (next) qc.setQueryData(key, next);
    else qc.invalidateQueries({ queryKey: key });
    qc.invalidateQueries({ queryKey: ["invoices"] });
  };

  if (!inv) {
    return (
      <div className="grid h-64 place-items-center">
        <LoaderCircle className="size-6 animate-spin text-brand-600" />
      </div>
    );
  }

  const editable = inv.status === "needs_review" && can("invoices.capture");
  const status = INVOICE_STATUS[inv.status];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Link
            to="/invoices"
            className="glass grid size-10 place-items-center rounded-xl text-slate-600 hover:text-slate-900"
            aria-label="Back to invoices"
          >
            <ArrowLeft className="size-4" />
          </Link>
          <div>
            <h1 className="flex items-center gap-2 text-[22px] font-semibold tracking-tight text-slate-900">
              {inv.invoice_number ? `Invoice ${inv.invoice_number}` : `Invoice #${inv.id}`}
              {status && <Badge tone={status.tone}>{status.label}</Badge>}
            </h1>
            <p className="text-sm text-slate-500">
              Captured {formatDateTime(inv.uploaded_at)}
              {inv.uploaded_by && ` by ${inv.uploaded_by}`}
              {inv.processing_seconds != null &&
                ` · read in ${inv.processing_seconds.toFixed(1)} s`}
            </p>
          </div>
        </div>
        {editable && <ReprocessButton invoiceId={inv.id} onDone={refresh} />}
      </div>

      <AnimatePresence mode="wait">
        {inv.status === "processing" ? (
          <Processing key="processing" />
        ) : (
          <motion.div
            key="review"
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            className="grid gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]"
          >
            <div className="xl:sticky xl:top-6 xl:h-[calc(100dvh-8rem)]">
              <ImageViewer invoiceId={inv.id} pages={inv.pages.map((p) => p.page_no)} />
            </div>
            <div className="min-w-0 space-y-4">
              <Notices inv={inv} />
              <HeaderCard inv={inv} editable={editable} onSaved={refresh} />
              <LinesCard inv={inv} editable={editable} onChanged={() => refresh()} />
              {inv.status === "needs_review" && can("invoices.confirm") && (
                <DecisionBar
                  inv={inv}
                  onDone={(next) => {
                    refresh(next);
                    if (next.status === "rejected") navigate("/invoices");
                  }}
                />
              )}
              {inv.status === "confirmed" && (
                <GlassCard className="flex items-center gap-3 p-4 text-sm text-emerald-800">
                  <CircleCheckBig className="size-5 text-emerald-600" />
                  Confirmed by {inv.decided_by} on {formatDateTime(inv.decided_at)}. Stock was added
                  and recorded in the ledger.
                </GlassCard>
              )}
              {inv.status === "rejected" && (
                <GlassCard className="flex items-center gap-3 p-4 text-sm text-slate-700">
                  <Ban className="size-5 text-slate-500" /> Rejected by {inv.decided_by}:{" "}
                  {inv.reject_reason}
                </GlassCard>
              )}
            </div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function Processing() {
  return (
    <motion.div initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }}>
      <GlassCard className="flex flex-col items-center justify-center gap-4 px-6 py-20 text-center">
        <div className="relative grid size-16 place-items-center rounded-2xl bg-brand-50 text-brand-700 ring-1 ring-brand-100">
          <ScanLine className="size-7" />
          <motion.span
            className="absolute inset-x-2 h-0.5 rounded bg-brand-500/80"
            animate={{ top: ["20%", "80%", "20%"] }}
            transition={{ duration: 1.6, repeat: Infinity, ease: "easeInOut" }}
          />
        </div>
        <div>
          <p className="font-medium text-slate-900">Reading the invoice…</p>
          <p className="mt-1 text-sm text-slate-500">
            Straightening the photo, reading the text and matching products. Usually under 15
            seconds.
          </p>
        </div>
      </GlassCard>
    </motion.div>
  );
}

function Notices({ inv }: { inv: InvoiceOut }) {
  return (
    <>
      {inv.processing_error && (
        <div className="flex gap-2.5 rounded-xl border border-amber-200/80 bg-amber-50/80 p-3 text-[13px] text-amber-900">
          <CircleAlert className="mt-px size-4 shrink-0" /> {inv.processing_error}
        </div>
      )}
      {inv.duplicates.length > 0 && inv.status === "needs_review" && (
        <div className="flex gap-2.5 rounded-xl border border-rose-200/80 bg-rose-50/80 p-3 text-[13px] text-rose-800">
          <Copy className="mt-px size-4 shrink-0" />
          <div>
            This may be the same invoice as{" "}
            {inv.duplicates.map((d, i) => (
              <span key={d.id}>
                {i > 0 && ", "}
                <Link className="font-medium underline" to={`/invoices/${d.id}`}>
                  #{d.id} {d.invoice_number ?? ""} ({INVOICE_STATUS[d.status]?.label})
                </Link>
              </span>
            ))}
            . Check before confirming.
          </div>
        </div>
      )}
    </>
  );
}

function ReprocessButton({
  invoiceId,
  onDone,
}: {
  invoiceId: number;
  onDone: (i: InvoiceOut) => void;
}) {
  const run = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/invoices/{invoice_id}/reprocess", {
          params: { path: { invoice_id: invoiceId } },
        }),
      ),
    onSuccess: onDone,
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not re-read."),
  });
  return (
    <Tooltip content="Read the photo again. Your edits to the lines will be replaced.">
      <Button
        variant="secondary"
        size="sm"
        icon={RefreshCw}
        loading={run.isPending}
        onClick={() => run.mutate()}
      >
        Read again
      </Button>
    </Tooltip>
  );
}

function HeaderCard({
  inv,
  editable,
  onSaved,
}: {
  inv: InvoiceOut;
  editable: boolean;
  onSaved: (i: InvoiceOut) => void;
}) {
  const { data: suppliers } = useQuery({
    queryKey: ["suppliers", { q: "", status: "active" }],
    queryFn: () =>
      unwrap(api.GET("/api/v1/suppliers", { params: { query: { status: "active" } } })),
  });
  const save = useMutation({
    mutationFn: (body: Record<string, unknown>) =>
      unwrap(
        api.PATCH("/api/v1/invoices/{invoice_id}", {
          params: { path: { invoice_id: inv.id } },
          body,
        }),
      ),
    onSuccess: onSaved,
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not save."),
  });
  return (
    <GlassCard className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
      <Field label="Supplier" htmlFor="h-supplier">
        <Select
          id="h-supplier"
          disabled={!editable}
          value={inv.supplier_id ?? ""}
          onChange={(e) =>
            save.mutate({ supplier_id: e.target.value ? Number(e.target.value) : null })
          }
        >
          <option value="">Choose supplier</option>
          {suppliers?.map((s) => (
            <option key={s.id} value={s.id}>
              {s.name}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Invoice number" htmlFor="h-number">
        <EditText
          id="h-number"
          value={inv.invoice_number}
          disabled={!editable}
          onSave={(v) => save.mutate({ invoice_number: v || null })}
        />
      </Field>
      <Field label="Invoice date" htmlFor="h-date">
        <Input
          id="h-date"
          type="date"
          disabled={!editable}
          defaultValue={inv.invoice_date ?? ""}
          key={inv.invoice_date ?? "none"}
          onBlur={(e) =>
            e.target.value !== (inv.invoice_date ?? "") &&
            save.mutate({ invoice_date: e.target.value || null })
          }
        />
      </Field>
      <Field label="Total (Rs)" htmlFor="h-total">
        <EditText
          id="h-total"
          value={inv.total}
          disabled={!editable}
          inputMode="decimal"
          onSave={(v) => save.mutate({ total: v || null })}
        />
      </Field>
    </GlassCard>
  );
}

/** Text input that saves on blur (or Enter) only when the value actually changed. */
function EditText({
  id,
  value,
  onSave,
  disabled,
  inputMode,
  className,
  placeholder,
}: {
  id?: string;
  value: string | number | null | undefined;
  onSave: (v: string) => void;
  disabled?: boolean;
  inputMode?: "decimal" | "numeric" | "text";
  className?: string;
  placeholder?: string;
}) {
  const initial = value == null ? "" : String(value);
  return (
    <Input
      id={id}
      key={initial}
      defaultValue={initial}
      disabled={disabled}
      inputMode={inputMode}
      placeholder={placeholder}
      className={className}
      onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
      onBlur={(e) => e.target.value.trim() !== initial && onSave(e.target.value.trim())}
    />
  );
}

function LinesCard({
  inv,
  editable,
  onChanged,
}: {
  inv: InvoiceOut;
  editable: boolean;
  onChanged: () => void;
}) {
  const path = { invoice_id: inv.id };
  const patch = useMutation({
    mutationFn: ({ line, body }: { line: InvoiceLine; body: LinePatch }) =>
      unwrap(
        api.PATCH("/api/v1/invoices/{invoice_id}/lines/{line_id}", {
          params: { path: { ...path, line_id: line.id } },
          body,
        }),
      ),
    onSuccess: onChanged,
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not save the line."),
  });
  const add = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/invoices/{invoice_id}/lines", {
          params: { path },
          body: { description: "New line" },
        }),
      ),
    onSuccess: onChanged,
  });
  const remove = useMutation({
    mutationFn: (line: InvoiceLine) =>
      unwrap(
        api.DELETE("/api/v1/invoices/{invoice_id}/lines/{line_id}", {
          params: { path: { ...path, line_id: line.id } },
        }),
      ),
    onSuccess: onChanged,
  });
  const save = (line: InvoiceLine, body: LinePatch) => patch.mutate({ line, body });
  const num = (v: string) => (v === "" ? null : Number(v));

  return (
    <GlassCard className="overflow-hidden">
      <div className="flex items-center justify-between border-b border-slate-900/[0.06] px-4 py-3">
        <p className="text-sm font-medium text-slate-900">
          Lines <span className="text-slate-400">({inv.lines.length})</span>
        </p>
        {editable && (
          <Button
            size="sm"
            variant="ghost"
            icon={Plus}
            loading={add.isPending}
            onClick={() => add.mutate()}
          >
            Add line
          </Button>
        )}
      </div>
      <div className="overflow-x-auto">
        <table className="w-full min-w-[980px] text-[13px]">
          <thead className="bg-white/40 text-left text-[11px] uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-3 py-2 font-medium">Product</th>
              <th className="px-2 py-2 font-medium">Batch</th>
              <th className="px-2 py-2 font-medium">Expiry</th>
              <th className="px-2 py-2 font-medium">Qty</th>
              <th className="px-2 py-2 font-medium">Bonus</th>
              <th className="px-2 py-2 font-medium">Unit</th>
              <th className="px-2 py-2 font-medium">Rate</th>
              <th className="px-2 py-2 font-medium">Amount</th>
              <th className="px-2 py-2 font-medium">Check</th>
              <th />
            </tr>
          </thead>
          <tbody>
            <AnimatePresence initial={false}>
              {inv.lines.map((line) => (
                <motion.tr
                  key={line.id}
                  layout
                  initial={{ opacity: 0 }}
                  animate={{ opacity: 1 }}
                  exit={{ opacity: 0 }}
                  className={cn(
                    "border-t border-slate-900/[0.05] align-top",
                    line.flags.some((f) => FLAGS[f]?.tone === "danger") && "bg-rose-50/40",
                  )}
                >
                  <td className="w-72 px-3 py-2">
                    <ProductPicker
                      line={line}
                      disabled={!editable}
                      onPick={(id) => save(line, { product_id: id })}
                    />
                    <p
                      className="mt-1 line-clamp-1 text-[11.5px] text-slate-400"
                      title={line.description}
                    >
                      Invoice says: {line.description}
                    </p>
                  </td>
                  <td className="px-2 py-2">
                    <EditText
                      value={line.batch_no}
                      disabled={!editable}
                      className="h-8 w-28 font-mono uppercase"
                      onSave={(v) => save(line, { batch_no: v || null })}
                    />
                  </td>
                  <td className="px-2 py-2">
                    <EditText
                      value={line.expiry_text}
                      disabled={!editable}
                      placeholder="MM/YYYY"
                      className="h-8 w-24"
                      onSave={(v) => save(line, { expiry_text: v || null })}
                    />
                  </td>
                  <td className="px-2 py-2">
                    <EditText
                      value={line.quantity}
                      disabled={!editable}
                      inputMode="numeric"
                      className="h-8 w-16 text-right"
                      onSave={(v) => save(line, { quantity: num(v) })}
                    />
                  </td>
                  <td className="px-2 py-2">
                    <EditText
                      value={line.bonus}
                      disabled={!editable}
                      inputMode="numeric"
                      className="h-8 w-14 text-right"
                      onSave={(v) => save(line, { bonus: num(v) })}
                    />
                  </td>
                  <td className="px-2 py-2">
                    <UnitSelect
                      line={line}
                      disabled={!editable}
                      onChange={(u) => save(line, { unit: u })}
                    />
                  </td>
                  <td className="px-2 py-2">
                    <EditText
                      value={line.rate}
                      disabled={!editable}
                      inputMode="decimal"
                      className="h-8 w-24 text-right"
                      onSave={(v) => save(line, { rate: v || null })}
                    />
                    {line.last_rate && (
                      <p className="mt-0.5 text-right text-[11px] text-slate-400">
                        last {formatPKR(line.last_rate)}
                      </p>
                    )}
                  </td>
                  <td className="px-2 py-2">
                    <EditText
                      value={line.line_total}
                      disabled={!editable}
                      inputMode="decimal"
                      className="h-8 w-24 text-right"
                      onSave={(v) => save(line, { line_total: v || null })}
                    />
                  </td>
                  <td className="px-2 py-2">
                    <div className="flex max-w-44 flex-wrap gap-1">
                      {line.flags.length === 0 ? (
                        <Badge tone="success" icon={CircleCheckBig}>
                          OK
                        </Badge>
                      ) : (
                        line.flags.map((f) => {
                          const meta = FLAGS[f];
                          const pct =
                            f === "price_change" && line.price_change_pct != null
                              ? ` ${line.price_change_pct > 0 ? "+" : ""}${line.price_change_pct}%`
                              : "";
                          return meta ? (
                            <Badge key={f} tone={meta.tone} icon={meta.icon}>
                              {meta.label}
                              {pct}
                            </Badge>
                          ) : (
                            <Badge key={f}>{f}</Badge>
                          );
                        })
                      )}
                    </div>
                  </td>
                  <td className="px-2 py-2">
                    {editable && (
                      <button
                        aria-label="Remove line"
                        onClick={() => remove.mutate(line)}
                        className="grid size-8 place-items-center rounded-lg text-slate-400 hover:bg-white/70 hover:text-rose-600"
                      >
                        <Trash2 className="size-4" />
                      </button>
                    )}
                  </td>
                </motion.tr>
              ))}
            </AnimatePresence>
          </tbody>
        </table>
      </div>
    </GlassCard>
  );
}

function ProductPicker({
  line,
  disabled,
  onPick,
}: {
  line: InvoiceLine;
  disabled: boolean;
  onPick: (id: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState(line.description.slice(0, 30));
  const query = useDebounced(q.trim());
  const suggestions = matchCandidates(line.extracted);
  const { data } = useQuery({
    queryKey: ["products", { q: query, picker: true }],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products", { params: { query: { q: query || undefined, limit: 8 } } }),
      ),
    enabled: open,
  });
  return (
    <Popover.Root open={open} onOpenChange={setOpen}>
      <Popover.Trigger asChild disabled={disabled}>
        <button
          className={cn(
            "glass-inset flex h-8 w-full items-center justify-between gap-2 rounded-lg px-2.5 text-left text-[13px]",
            line.product_name ? "text-slate-900" : "text-rose-700",
            !disabled && "hover:bg-white/80",
          )}
        >
          <span className="truncate font-medium">{line.product_name ?? "Choose product…"}</span>
          {line.match_score != null && line.match_score < 1 && (
            <span
              className={cn(
                "shrink-0 text-[11px] font-medium",
                scoreTone(line.match_score) === "success"
                  ? "text-emerald-600"
                  : scoreTone(line.match_score) === "warning"
                    ? "text-amber-600"
                    : "text-rose-600",
              )}
              title="How closely the invoice text matches this catalogue product"
            >
              {Math.round(line.match_score * 100)}%
            </span>
          )}
        </button>
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          align="start"
          sideOffset={6}
          className="glass-strong z-50 w-80 rounded-xl p-2"
        >
          {suggestions.length > 0 && (
            <div className="mb-2">
              <p className="px-1 pb-1 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
                Closest matches
              </p>
              <ul>
                {suggestions.map((c) => (
                  <li key={c.product_id}>
                    <button
                      className={cn(
                        "flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-left text-[13px] hover:bg-white/80",
                        c.product_id === line.product_id && "bg-brand-50/80",
                      )}
                      onClick={() => {
                        onPick(c.product_id);
                        setOpen(false);
                      }}
                    >
                      <span className="truncate font-medium text-slate-900">{c.label}</span>
                      <Badge tone={scoreTone(c.score)}>{Math.round(c.score * 100)}%</Badge>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          )}
          <Input
            autoFocus
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search catalogue"
            className="h-9"
          />
          <ul className="mt-2 max-h-64 overflow-y-auto">
            {data?.items.map((p) => (
              <li key={p.id}>
                <button
                  className="w-full rounded-lg px-2.5 py-2 text-left hover:bg-white/80"
                  onClick={() => {
                    onPick(p.id);
                    setOpen(false);
                  }}
                >
                  <p className="text-[13px] font-medium text-slate-900">
                    {p.brand_name} {p.strength !== "-" && p.strength}
                  </p>
                  <p className="text-[11.5px] text-slate-500">
                    {p.generic_name} · {p.pack_size}
                  </p>
                </button>
              </li>
            ))}
            {data && data.items.length === 0 && (
              <li className="px-2.5 py-3 text-[12.5px] text-slate-500">
                Not in the catalogue. Add it under Products first.
              </li>
            )}
          </ul>
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}

function UnitSelect({
  line,
  disabled,
  onChange,
}: {
  line: InvoiceLine;
  disabled: boolean;
  onChange: (u: string) => void;
}) {
  const { data: product } = useQuery({
    queryKey: ["product", line.product_id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/products/{product_id}", {
          params: { path: { product_id: line.product_id ?? 0 } },
        }),
      ),
    enabled: line.product_id != null,
    staleTime: 60_000,
  });
  if (!product) return <span className="text-slate-400">{line.unit ?? "—"}</span>;
  return (
    <Select
      aria-label="Unit"
      disabled={disabled}
      value={line.unit ?? product.base_unit}
      onChange={(e) => onChange(e.target.value)}
      className="h-8 w-28"
    >
      <option value={product.base_unit}>{product.base_unit}</option>
      {product.units.map((u) => (
        <option key={u.name} value={u.name}>
          {u.name} ({u.factor})
        </option>
      ))}
    </Select>
  );
}

function DecisionBar({ inv, onDone }: { inv: InvoiceOut; onDone: (i: InvoiceOut) => void }) {
  const [dialog, setDialog] = useState<"confirm" | "reject" | null>(null);
  const [reason, setReason] = useState("");
  const path = { params: { path: { invoice_id: inv.id } } };
  const hasConfirmedDuplicate = inv.duplicates.some((d) => d.status === "confirmed");
  const units = inv.lines.reduce((n, l) => n + (l.quantity ?? 0) + (l.bonus ?? 0), 0);

  const decide = useMutation({
    mutationFn: (kind: "confirm" | "reject") =>
      kind === "confirm"
        ? unwrap(
            api.POST("/api/v1/invoices/{invoice_id}/confirm", {
              ...path,
              body: { override_reason: reason || null },
            }),
          )
        : unwrap(api.POST("/api/v1/invoices/{invoice_id}/reject", { ...path, body: { reason } })),
    onSuccess: (next) => {
      setDialog(null);
      setReason("");
      toast.success(next.status === "confirmed" ? "Invoice confirmed" : "Invoice rejected", {
        description:
          next.status === "confirmed" ? "Stock was added and recorded in the ledger." : undefined,
      });
      onDone(next);
    },
    onError: (e) =>
      toast.error(e instanceof ApiError ? e.message : "Could not save the decision.", {
        description:
          e instanceof ApiError
            ? e.details
                .map((d) => d.issue)
                .slice(0, 3)
                .join(" · ") || undefined
            : undefined,
      }),
  });

  return (
    <GlassCard className="p-4">
      {inv.problems.length > 0 ? (
        <div className="mb-3">
          <p className="mb-1.5 flex items-center gap-2 text-sm font-medium text-slate-900">
            <ListChecks className="size-4 text-amber-600" /> Before confirming, fix:
          </p>
          <ul className="ml-6 list-disc space-y-0.5 text-[13px] text-slate-600">
            {inv.problems.slice(0, 8).map((p) => (
              <li key={p}>{p}</li>
            ))}
            {inv.problems.length > 8 && <li>…and {inv.problems.length - 8} more</li>}
          </ul>
        </div>
      ) : (
        <p className="mb-3 flex items-center gap-2 text-sm text-emerald-700">
          <CircleCheckBig className="size-4" /> Everything required is filled in. Compare each line
          with the photo, then confirm.
        </p>
      )}
      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="ghost" icon={Ban} onClick={() => setDialog("reject")}>
          Reject
        </Button>
        <Button
          icon={CircleCheckBig}
          disabled={inv.problems.length > 0}
          onClick={() => setDialog("confirm")}
        >
          Confirm into stock
        </Button>
      </div>

      <Dialog
        open={dialog === "confirm"}
        onOpenChange={(o) => !o && setDialog(null)}
        title="Add this invoice to stock?"
        description={`${inv.lines.length} lines (${units} packs incl. bonus) will be added to stock and recorded in the ledger. This cannot be undone; mistakes are corrected with a new stock entry.`}
        footer={
          <>
            <Button variant="ghost" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button
              icon={CircleCheckBig}
              loading={decide.isPending}
              disabled={hasConfirmedDuplicate && reason.trim().length < 3}
              onClick={() => decide.mutate("confirm")}
            >
              Confirm
            </Button>
          </>
        }
      >
        {hasConfirmedDuplicate && (
          <Field
            label="Why is this not a duplicate?"
            htmlFor="dup-reason"
            hint="Required: an invoice like this was already confirmed."
          >
            <Textarea
              id="dup-reason"
              rows={2}
              value={reason}
              onChange={(e) => setReason(e.target.value)}
            />
          </Field>
        )}
      </Dialog>

      <Dialog
        open={dialog === "reject"}
        onOpenChange={(o) => !o && setDialog(null)}
        title="Reject this invoice?"
        description="Stock will not change. The photo is kept for the retention period."
        footer={
          <>
            <Button variant="ghost" onClick={() => setDialog(null)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              icon={Ban}
              loading={decide.isPending}
              disabled={reason.trim().length < 3}
              onClick={() => decide.mutate("reject")}
            >
              Reject
            </Button>
          </>
        }
      >
        <Field label="Reason" htmlFor="rej-reason">
          <Textarea
            id="rej-reason"
            rows={2}
            placeholder="Wrong invoice, unreadable photo…"
            value={reason}
            onChange={(e) => setReason(e.target.value)}
          />
        </Field>
      </Dialog>
    </GlassCard>
  );
}
