import { ApiError, unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  Checkbox,
  cn,
  Dialog,
  EmptyState,
  Field,
  GlassCard,
  Input,
  listContainer,
  listItem,
  PageHeader,
  PasswordInput,
  rowClass,
  Sheet,
  Skeleton,
  Table,
  TD,
  TH,
  THead,
  Textarea,
  toast,
} from "@pharmnetix/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Banknote,
  CreditCard,
  Lock,
  Printer,
  ReceiptText,
  Smartphone,
  Undo2,
  Wallet,
  type LucideIcon,
} from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { api } from "@/lib/api";
import { formatDateTime, formatPKR } from "@/lib/format";
import { PAYMENT_LABEL, posKeys, type SaleOut } from "@/lib/pos";
import { PrintableReceipt, Receipt } from "./Receipt";

export function SalesPage() {
  const [openId, setOpenId] = useState<number | null>(null);
  const [closing, setClosing] = useState(false);
  const { data: day } = useQuery({
    queryKey: posKeys.day,
    queryFn: () => unwrap(api.GET("/api/v1/pos/closings/today")),
  });
  const { data: sales, isLoading } = useQuery({
    queryKey: posKeys.sales,
    queryFn: () => unwrap(api.GET("/api/v1/pos/sales")),
  });

  return (
    <>
      <PageHeader
        icon={ReceiptText}
        title="Today's bills"
        description="Reprint receipts, take returns and close the till at the end of the day."
        actions={
          day?.closed ? (
            <Badge tone="neutral" icon={Lock}>
              Till closed
            </Badge>
          ) : (
            <Button icon={Lock} onClick={() => setClosing(true)} disabled={!day}>
              Close the till
            </Button>
          )
        }
      />

      <motion.div
        variants={listContainer}
        initial="hidden"
        animate="show"
        className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-4"
      >
        <Tile icon={ReceiptText} label="Bills" value={day ? String(day.sales_count) : undefined} />
        <Tile icon={Banknote} label="Cash sales" value={day && formatPKR(day.totals.cash ?? "0")} />
        <Tile
          icon={CreditCard}
          label="Card & wallet"
          value={day && formatPKR(Number(day.totals.card ?? 0) + Number(day.totals.wallet ?? 0))}
        />
        <Tile
          icon={Wallet}
          label="Cash expected in till"
          value={day && formatPKR(day.expected_cash)}
          hint={
            day && Number(day.refunds) > 0 ? `after ${formatPKR(day.refunds)} refunds` : undefined
          }
        />
      </motion.div>

      {day?.closed && day.closing && (
        <GlassCard className="mb-5 flex flex-wrap items-center gap-x-6 gap-y-1 px-5 py-3 text-sm">
          <span className="font-medium text-slate-900">
            Closed {formatDateTime(String(day.closing.closed_at))}
          </span>
          <span className="text-slate-600">
            Counted {formatPKR(String(day.closing.counted_cash))}
          </span>
          <DiffText value={String(day.closing.difference)} />
          {day.closing.note ? (
            <span className="text-slate-500">“{String(day.closing.note)}”</span>
          ) : null}
        </GlassCard>
      )}

      <GlassCard className="overflow-hidden">
        {isLoading ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2].map((i) => (
              <Skeleton key={i} className="h-10" />
            ))}
          </div>
        ) : !sales?.length ? (
          <div className="p-6">
            <EmptyState icon={ReceiptText} title="No bills yet today">
              Sales made at the counter appear here.
            </EmptyState>
          </div>
        ) : (
          <Table>
            <THead>
              <tr>
                <TH>Receipt</TH>
                <TH>Time</TH>
                <TH>Cashier</TH>
                <TH>Items</TH>
                <TH>Paid by</TH>
                <TH className="text-right">Total</TH>
              </tr>
            </THead>
            <motion.tbody variants={listContainer} initial="hidden" animate="show">
              {sales.map((s) => (
                <motion.tr
                  key={s.id}
                  variants={listItem}
                  className={cn(rowClass, "cursor-pointer")}
                  onClick={() => setOpenId(s.id)}
                >
                  <TD className="font-medium text-slate-900">{s.receipt_no}</TD>
                  <TD>{formatDateTime(s.created_at)}</TD>
                  <TD>{s.cashier ?? "—"}</TD>
                  <TD>{s.items}</TD>
                  <TD>
                    <Badge icon={METHOD_ICON[s.payment_method]}>
                      {PAYMENT_LABEL[s.payment_method]}
                    </Badge>
                  </TD>
                  <TD className="text-right font-medium tabular-nums text-slate-900">
                    {formatPKR(s.total)}
                  </TD>
                </motion.tr>
              ))}
            </motion.tbody>
          </Table>
        )}
      </GlassCard>

      <SaleSheet saleId={openId} tillClosed={!!day?.closed} onClose={() => setOpenId(null)} />
      {day && !day.closed && (
        <ClosingDialog
          open={closing}
          expected={day.expected_cash}
          onClose={() => setClosing(false)}
        />
      )}
    </>
  );
}

const METHOD_ICON: Record<SaleOut["payment_method"], LucideIcon> = {
  cash: Banknote,
  card: CreditCard,
  wallet: Smartphone,
};

function Tile({
  icon: Icon,
  label,
  value,
  hint,
}: {
  icon: LucideIcon;
  label: string;
  value: string | undefined;
  hint?: string;
}) {
  return (
    <motion.div variants={listItem}>
      <GlassCard className="flex items-center gap-3 p-4">
        <div className="glass-inset grid size-10 place-items-center rounded-xl text-brand-700">
          <Icon className="size-5" />
        </div>
        <div className="min-w-0">
          <p className="text-[12px] font-medium text-slate-500">{label}</p>
          {value === undefined ? (
            <Skeleton className="mt-1 h-6 w-20" />
          ) : (
            <p className="text-lg font-semibold tabular-nums text-slate-900">{value}</p>
          )}
          {hint && <p className="text-[11px] text-slate-400">{hint}</p>}
        </div>
      </GlassCard>
    </motion.div>
  );
}

function DiffText({ value }: { value: string }) {
  const n = Number(value);
  return (
    <span
      className={cn(
        "font-medium tabular-nums",
        n === 0 ? "text-emerald-700" : n > 0 ? "text-indigo-700" : "text-rose-700",
      )}
    >
      {n === 0 ? "Till matches" : n > 0 ? `Over by ${formatPKR(n)}` : `Short by ${formatPKR(-n)}`}
    </span>
  );
}

// ---- receipt + returns ---------------------------------------------------------------------

function SaleSheet({
  saleId,
  tillClosed,
  onClose,
}: {
  saleId: number | null;
  tillClosed: boolean;
  onClose: () => void;
}) {
  const [returning, setReturning] = useState(false);
  const { data: sale } = useQuery({
    queryKey: posKeys.sale(saleId ?? 0),
    queryFn: () =>
      unwrap(api.GET("/api/v1/pos/sales/{sale_id}", { params: { path: { sale_id: saleId! } } })),
    enabled: saleId !== null,
  });
  const returnable = sale?.lines.some((l) => l.returned_base_qty < l.base_qty) ?? false;

  return (
    <Sheet
      open={saleId !== null}
      onOpenChange={(o) => !o && onClose()}
      title={sale?.receipt_no ?? "Receipt"}
      description={sale ? formatDateTime(sale.created_at) : undefined}
      footer={
        sale && (
          <>
            <Button
              variant="secondary"
              icon={Undo2}
              disabled={!returnable || tillClosed}
              onClick={() => setReturning(true)}
            >
              Return items
            </Button>
            <Button icon={Printer} onClick={() => window.print()}>
              Reprint
            </Button>
          </>
        )
      }
    >
      {sale ? (
        <>
          <div className="glass-inset mx-auto max-w-sm rounded-xl bg-white/80 p-4">
            <Receipt sale={sale} />
          </div>
          {saleId !== null && !returning && <PrintableReceipt sale={sale} />}
          <ReturnDialog sale={returning ? sale : null} onClose={() => setReturning(false)} />
        </>
      ) : (
        <Skeleton className="h-80" />
      )}
    </Sheet>
  );
}

function ReturnDialog({ sale, onClose }: { sale: SaleOut | null; onClose: () => void }) {
  return (
    <Dialog
      open={sale !== null}
      onOpenChange={(o) => !o && onClose()}
      title="Return items"
      description={sale ? `From ${sale.receipt_no}. Refunds are paid in cash.` : undefined}
      className="max-w-xl"
    >
      {sale && <ReturnForm key={sale.id} sale={sale} onClose={onClose} />}
    </Dialog>
  );
}

function ReturnForm({ sale, onClose }: { sale: SaleOut; onClose: () => void }) {
  const qc = useQueryClient();
  const [qty, setQty] = useState<Record<number, string>>({});
  const [resaleable, setResaleable] = useState<Record<number, boolean>>({});
  const [reason, setReason] = useState("");
  const [needsApproval, setNeedsApproval] = useState(false);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");

  const lines = sale.lines.map((l) => {
    const factor = l.base_qty / l.qty;
    return { ...l, factor, left: (l.base_qty - l.returned_base_qty) / factor };
  });
  const chosen = lines
    .map((l) => ({ line: l, n: Number(qty[l.id] || 0) }))
    .filter(({ n }) => n > 0);
  const invalid = chosen.some(({ line, n }) => !Number.isInteger(n) || n > line.left);

  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/pos/sales/{sale_id}/returns", {
          params: { path: { sale_id: sale.id } },
          body: {
            lines: chosen.map(({ line, n }) => ({
              sale_line_id: line.id,
              qty: n,
              resaleable: resaleable[line.id] ?? true,
            })),
            reason: reason.trim(),
            approval: needsApproval ? { username: username.trim(), password } : null,
          },
        }),
      ),
    onSuccess: (ret) => {
      toast.success(`Refund ${formatPKR(ret.refund_total)}`, {
        description: "Return recorded. Resaleable items are back in stock.",
      });
      qc.invalidateQueries({ queryKey: ["pos"] });
      qc.invalidateQueries({ queryKey: ["stock"] });
      onClose();
    },
    onError: (e) => {
      if (e instanceof ApiError && e.code === "approval_required") setNeedsApproval(true);
      else toast.error(e instanceof ApiError ? e.message : "Could not record the return.");
      setPassword("");
    },
  });
  const ready =
    chosen.length > 0 &&
    !invalid &&
    reason.trim().length >= 3 &&
    (!needsApproval || (username.trim() !== "" && password !== ""));

  return (
    <form
      className="space-y-5"
      onSubmit={(e) => {
        e.preventDefault();
        if (ready) save.mutate();
      }}
    >
      <ul className="space-y-2">
        {lines.map((l) => (
          <li
            key={l.id}
            className="glass-inset flex flex-wrap items-center gap-3 rounded-xl px-3 py-2.5"
          >
            <div className="min-w-40 flex-1">
              <p className="font-medium text-slate-900">{l.description}</p>
              <p className="text-[12px] text-slate-500">
                Sold {l.qty} {l.unit} · {l.left} can be returned
              </p>
            </div>
            <Input
              aria-label={`Return quantity of ${l.description}`}
              inputMode="numeric"
              placeholder="0"
              disabled={l.left <= 0}
              value={qty[l.id] ?? ""}
              onChange={(e) => setQty((q) => ({ ...q, [l.id]: e.target.value.replace(/\D/g, "") }))}
              aria-invalid={Number(qty[l.id] || 0) > l.left}
              className="h-9 w-16 text-center"
            />
            <span className="text-[13px] text-slate-500">{l.unit}</span>
            <Checkbox
              label="Back to shelf"
              checked={resaleable[l.id] ?? true}
              onCheckedChange={(v) => setResaleable((r) => ({ ...r, [l.id]: v }))}
              disabled={l.left <= 0}
            />
          </li>
        ))}
      </ul>
      {invalid && (
        <p className="text-[13px] text-rose-700">A quantity is more than can still be returned.</p>
      )}
      <Field label="Reason" htmlFor="r-reason" hint="Recorded in the audit log.">
        <Textarea
          id="r-reason"
          rows={2}
          maxLength={500}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder="e.g. Doctor changed the prescription"
        />
      </Field>
      {needsApproval && (
        <div className="space-y-3 rounded-xl border border-amber-200/80 bg-amber-50/70 p-4">
          <p className="text-[13px] font-medium text-amber-900">
            Returning a controlled medicine needs a pharmacist&apos;s approval.
          </p>
          <div className="grid gap-3 sm:grid-cols-2">
            <Field label="Their username" htmlFor="r-user">
              <Input
                id="r-user"
                autoComplete="off"
                value={username}
                onChange={(e) => setUsername(e.target.value)}
              />
            </Field>
            <Field label="Their password" htmlFor="r-pass">
              <PasswordInput
                id="r-pass"
                autoComplete="off"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
              />
            </Field>
          </div>
        </div>
      )}
      <div className="flex justify-end gap-2">
        <Button variant="secondary" onClick={onClose}>
          Cancel
        </Button>
        <Button type="submit" icon={Undo2} disabled={!ready} loading={save.isPending}>
          Record return
        </Button>
      </div>
    </form>
  );
}

// ---- closing -------------------------------------------------------------------------------

function ClosingDialog({
  open,
  expected,
  onClose,
}: {
  open: boolean;
  expected: string;
  onClose: () => void;
}) {
  const qc = useQueryClient();
  const [counted, setCounted] = useState("");
  const [note, setNote] = useState("");
  const valid = /^\d+(\.\d{1,2})?$/.test(counted.trim());
  const diff = valid ? Math.round((Number(counted) - Number(expected)) * 100) / 100 : null;

  const close = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/pos/closings", {
          body: { counted_cash: counted.trim(), note: note.trim() || null },
        }),
      ),
    onSuccess: () => {
      toast.success("Till closed for today");
      qc.invalidateQueries({ queryKey: ["pos"] });
      onClose();
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not close the till."),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title="Close the till"
      description="Count the cash in the drawer. After closing, no more sales or returns today."
    >
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          if (valid) close.mutate();
        }}
      >
        <div className="glass-inset flex justify-between rounded-xl px-4 py-3 text-sm">
          <span className="text-slate-500">Cash expected</span>
          <span className="font-semibold tabular-nums text-slate-900">{formatPKR(expected)}</span>
        </div>
        <Field label="Cash counted (Rs)" htmlFor="c-counted">
          <Input
            id="c-counted"
            inputMode="decimal"
            autoFocus
            value={counted}
            onChange={(e) => setCounted(e.target.value)}
            className="text-lg tabular-nums"
          />
        </Field>
        <p className="text-sm" aria-live="polite">
          {diff === null ? (
            <span className="text-slate-400">Enter the amount counted.</span>
          ) : (
            <DiffText value={String(diff)} />
          )}
        </p>
        <Field label="Note (optional)" htmlFor="c-note">
          <Textarea
            id="c-note"
            rows={2}
            maxLength={500}
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </Field>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" icon={Lock} disabled={!valid} loading={close.isPending}>
            Close till
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
