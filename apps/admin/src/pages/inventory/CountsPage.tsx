import { ApiError, unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  Dialog,
  EmptyState,
  Field,
  Input,
  listContainer,
  listItem,
  PageHeader,
  rowClass,
  Select,
  Sheet,
  Skeleton,
  Table,
  TD,
  TH,
  THead,
  toast,
} from "@pharmnetix/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CircleCheckBig, ClipboardCheck, ClipboardList, Plus, Save, Send, X } from "lucide-react";
import { motion } from "motion/react";
import { useState } from "react";
import { useSession } from "@/auth/context";
import { api, type CountDetailOut } from "@/lib/api";
import { categoriesQuery } from "@/lib/catalogue";
import { formatDateTime } from "@/lib/format";
import { COUNT_STATUS, formatExpiry } from "@/lib/inventory";

const countsQuery = {
  queryKey: ["counts"],
  queryFn: () => unwrap(api.GET("/api/v1/inventory/counts")),
};

export function CountsPage() {
  const { data, isLoading } = useQuery(countsQuery);
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);

  return (
    <>
      <PageHeader
        icon={ClipboardCheck}
        title="Stock counts"
        description="Count the shelves, then a pharmacist approves the differences. Approved differences are posted to the ledger."
        actions={
          <Button icon={Plus} onClick={() => setCreating(true)}>
            New count
          </Button>
        }
      />
      <Table>
        <THead>
          <tr>
            <TH>Count</TH>
            <TH>Status</TH>
            <TH>Progress</TH>
            <TH>Differences</TH>
            <TH>Started</TH>
          </tr>
        </THead>
        {isLoading ? (
          <tbody>
            <tr className={rowClass}>
              <TD colSpan={5}>
                <Skeleton className="h-9 w-full" />
              </TD>
            </tr>
          </tbody>
        ) : (
          <motion.tbody variants={listContainer} initial="hidden" animate="show">
            {data?.map((c) => {
              const status = COUNT_STATUS[c.status];
              const pct = c.lines_total ? Math.round((c.lines_counted / c.lines_total) * 100) : 0;
              return (
                <motion.tr
                  key={c.id}
                  variants={listItem}
                  className={`${rowClass} cursor-pointer`}
                  onClick={() => setOpenId(c.id)}
                >
                  <TD>
                    <p className="font-medium text-slate-900">Count #{c.id}</p>
                    {c.note && <p className="text-[13px] text-slate-500">{c.note}</p>}
                  </TD>
                  <TD>{status && <Badge tone={status.tone}>{status.label}</Badge>}</TD>
                  <TD className="w-44">
                    <div className="h-1.5 overflow-hidden rounded-full bg-slate-200/70">
                      <motion.div
                        className="h-full rounded-full bg-brand-500"
                        initial={{ width: 0 }}
                        animate={{ width: `${pct}%` }}
                        transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
                      />
                    </div>
                    <p className="mt-1 text-[12px] text-slate-500">
                      {c.lines_counted} of {c.lines_total} batches
                    </p>
                  </TD>
                  <TD className="tabular-nums text-slate-600">
                    {c.lines_with_variance
                      ? `${c.lines_with_variance} lines · net ${signed(c.net_variance)}`
                      : "—"}
                  </TD>
                  <TD className="text-[13px] text-slate-500">
                    {formatDateTime(c.created_at)}
                    {c.created_by && <p className="text-[12px] text-slate-400">{c.created_by}</p>}
                  </TD>
                </motion.tr>
              );
            })}
          </motion.tbody>
        )}
      </Table>
      {!isLoading && !data?.length && (
        <EmptyState icon={ClipboardList} title="No stock counts yet">
          Start one for a category or the whole pharmacy.
        </EmptyState>
      )}

      <NewCountDialog
        open={creating}
        onClose={() => setCreating(false)}
        onCreated={(id) => {
          setCreating(false);
          setOpenId(id);
        }}
      />
      <CountSheet countId={openId} onClose={() => setOpenId(null)} />
    </>
  );
}

const signed = (n: number) => (n > 0 ? `+${n}` : n < 0 ? `−${Math.abs(n)}` : "0");

function NewCountDialog({
  open,
  onClose,
  onCreated,
}: {
  open: boolean;
  onClose: () => void;
  onCreated: (id: number) => void;
}) {
  const qc = useQueryClient();
  const { data: categories } = useQuery(categoriesQuery);
  const [categoryId, setCategoryId] = useState("");
  const [note, setNote] = useState("");
  const create = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/inventory/counts", {
          body: { category_id: categoryId ? Number(categoryId) : null, note: note || null },
        }),
      ),
    onSuccess: (c) => {
      qc.invalidateQueries({ queryKey: ["counts"] });
      toast.success(`Count #${c.id} started`, {
        description: `${c.lines_total} batches to count.`,
      });
      setNote("");
      onCreated(c.id);
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not start the count."),
  });

  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title="Start a stock count"
      description="Every batch with stock in the selection is listed. System quantities are frozen now; sales during the count are handled correctly."
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button icon={ClipboardList} loading={create.isPending} onClick={() => create.mutate()}>
            Start count
          </Button>
        </>
      }
    >
      <div className="space-y-4">
        <Field label="What to count" htmlFor="c-cat">
          <Select id="c-cat" value={categoryId} onChange={(e) => setCategoryId(e.target.value)}>
            <option value="">Whole pharmacy</option>
            {categories?.map((c) => (
              <option key={c.id} value={c.id}>
                {c.name}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Note (optional)" htmlFor="c-note">
          <Input
            id="c-note"
            placeholder="e.g. Month-end, shelf A"
            value={note}
            onChange={(e) => setNote(e.target.value)}
          />
        </Field>
      </div>
    </Dialog>
  );
}

function CountSheet({ countId, onClose }: { countId: number | null; onClose: () => void }) {
  return (
    <Sheet
      open={countId !== null}
      onOpenChange={(o) => !o && onClose()}
      title={countId ? `Stock count #${countId}` : ""}
      className="w-[min(760px,calc(100vw-1rem))]"
    >
      {countId && <CountBody key={countId} countId={countId} onClose={onClose} />}
    </Sheet>
  );
}

function CountBody({ countId, onClose }: { countId: number; onClose: () => void }) {
  const qc = useQueryClient();
  const { can } = useSession();
  const key = ["count", countId];
  const { data: count } = useQuery({
    queryKey: key,
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/inventory/counts/{count_id}", { params: { path: { count_id: countId } } }),
      ),
  });
  const [draft, setDraft] = useState<Record<number, string>>({});

  const apply = (c: CountDetailOut) => {
    qc.setQueryData(key, c);
    qc.invalidateQueries({ queryKey: ["counts"] });
  };
  const path = { params: { path: { count_id: countId } } };
  const changedEntries = () =>
    Object.entries(draft).map(([id, v]) => ({
      line_id: Number(id),
      counted_qty: v === "" ? null : Number(v),
    }));

  const save = useMutation({
    mutationFn: () =>
      unwrap(
        api.PUT("/api/v1/inventory/counts/{count_id}/entries", {
          ...path,
          body: { entries: changedEntries() },
        }),
      ),
    onSuccess: (c) => {
      apply(c);
      setDraft({});
      toast.success("Progress saved");
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not save."),
  });
  const submit = useMutation({
    mutationFn: async () => {
      if (Object.keys(draft).length) {
        await unwrap(
          api.PUT("/api/v1/inventory/counts/{count_id}/entries", {
            ...path,
            body: { entries: changedEntries() },
          }),
        );
      }
      return unwrap(api.POST("/api/v1/inventory/counts/{count_id}/submit", path));
    },
    onSuccess: (c) => {
      apply(c);
      setDraft({});
      toast.success("Sent for approval");
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not submit."),
  });
  const decide = useMutation({
    mutationFn: (kind: "approve" | "cancel") =>
      unwrap(
        kind === "approve"
          ? api.POST("/api/v1/inventory/counts/{count_id}/approve", path)
          : api.POST("/api/v1/inventory/counts/{count_id}/cancel", path),
      ),
    onSuccess: (c) => {
      apply(c);
      for (const k of [["stock"], ["batches"], ["movements"], ["inventory-alerts"]]) {
        qc.invalidateQueries({ queryKey: k });
      }
      toast.success(c.status === "approved" ? "Count approved" : "Count cancelled", {
        description:
          c.status === "approved"
            ? `${c.lines_with_variance} corrections posted to the ledger.`
            : undefined,
      });
      if (c.status === "cancelled") onClose();
    },
    onError: (e) => toast.error(e instanceof ApiError ? e.message : "Could not update the count."),
  });

  if (!count) return null;
  const editable = count.status === "open" && can("stock.adjust");
  const status = COUNT_STATUS[count.status];
  const valueOf = (lineId: number, counted: number | null) =>
    draft[lineId] ?? (counted === null ? "" : String(counted));

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 text-sm text-slate-500">
        {status && <Badge tone={status.tone}>{status.label}</Badge>}
        <span>
          Started {formatDateTime(count.created_at)}
          {count.created_by && ` by ${count.created_by}`}
        </span>
        {count.decided_by && (
          <span>
            · {count.status === "approved" ? "approved" : "closed"} by {count.decided_by}
          </span>
        )}
      </div>
      {count.note && <p className="text-sm text-slate-600">{count.note}</p>}

      <div className="glass-inset overflow-hidden rounded-2xl">
        <table className="w-full text-sm">
          <thead className="bg-white/50 text-left text-[11.5px] uppercase tracking-wide text-slate-500">
            <tr>
              <th className="px-3 py-2.5 font-medium">Product / batch</th>
              <th className="px-3 py-2.5 text-right font-medium">System</th>
              <th className="px-3 py-2.5 text-right font-medium">Counted</th>
              <th className="px-3 py-2.5 text-right font-medium">Difference</th>
            </tr>
          </thead>
          <tbody>
            {count.lines.map((line) => {
              const raw = valueOf(line.id, line.counted_qty);
              const counted = raw === "" ? null : Number(raw);
              const diff = counted === null ? null : counted - line.system_qty;
              return (
                <tr key={line.id} className="border-t border-slate-900/[0.05]">
                  <td className="px-3 py-2">
                    <p className="font-medium text-slate-800">{line.product_name}</p>
                    <p className="text-[12px] text-slate-500">
                      <span className="font-mono">{line.batch_no}</span> · exp{" "}
                      {formatExpiry(line.expiry_date)}
                    </p>
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums text-slate-600">
                    {line.system_qty}{" "}
                    <span className="text-[12px] text-slate-400">{line.base_unit}</span>
                  </td>
                  <td className="px-3 py-2 text-right">
                    {editable ? (
                      <Input
                        aria-label={`Counted ${line.product_name} ${line.batch_no}`}
                        inputMode="numeric"
                        className="ml-auto h-9 w-24 text-right tabular-nums"
                        value={raw}
                        onChange={(e) =>
                          /^\d{0,7}$/.test(e.target.value) &&
                          setDraft((d) => ({ ...d, [line.id]: e.target.value }))
                        }
                      />
                    ) : (
                      <span className="tabular-nums text-slate-800">{line.counted_qty ?? "—"}</span>
                    )}
                  </td>
                  <td
                    className={`px-3 py-2 text-right font-medium tabular-nums ${
                      diff === null || diff === 0
                        ? "text-slate-400"
                        : diff > 0
                          ? "text-emerald-700"
                          : "text-rose-700"
                    }`}
                  >
                    {diff === null ? "—" : diff === 0 ? "✓ 0" : signed(diff)}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap justify-end gap-2 pt-1">
        {count.status !== "approved" && count.status !== "cancelled" && can("stock.adjust") && (
          <Button
            variant="ghost"
            icon={X}
            loading={decide.isPending && decide.variables === "cancel"}
            onClick={() => decide.mutate("cancel")}
          >
            Cancel count
          </Button>
        )}
        {editable && (
          <>
            <Button
              variant="secondary"
              icon={Save}
              disabled={!Object.keys(draft).length}
              loading={save.isPending}
              onClick={() => save.mutate()}
            >
              Save progress
            </Button>
            <Button icon={Send} loading={submit.isPending} onClick={() => submit.mutate()}>
              Submit for approval
            </Button>
          </>
        )}
        {count.status === "submitted" && can("stock.approve") && (
          <Button
            icon={CircleCheckBig}
            loading={decide.isPending && decide.variables === "approve"}
            onClick={() => decide.mutate("approve")}
          >
            Approve {count.lines_with_variance}{" "}
            {count.lines_with_variance === 1 ? "correction" : "corrections"}
          </Button>
        )}
      </div>
    </div>
  );
}
