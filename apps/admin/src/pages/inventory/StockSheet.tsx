import { zodResolver } from "@hookform/resolvers/zod";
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
  Select,
  Sheet,
  TabPanel,
  Tabs,
  Textarea,
  toast,
} from "@pharmnetix/ui";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Boxes,
  CalendarClock,
  History,
  PackageMinus,
  PackagePlus,
  Trash2,
  Truck,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { useForm, useWatch } from "react-hook-form";
import { z } from "zod";
import { useSession } from "@/auth/context";
import { api, type BatchOut, type StockRow } from "@/lib/api";
import { formatDateTime, formatPKR } from "@/lib/format";
import { expiryBadge, formatExpiry, MOVEMENTS } from "@/lib/inventory";
import { formatQty, toBase, type UnitDef } from "@/lib/units";

type Product = StockRow["product"];

/** Everything that shows stock must refresh after a movement. */
function useInvalidateStock() {
  const qc = useQueryClient();
  return () =>
    Promise.all(
      [["stock"], ["batches"], ["movements"], ["inventory-alerts"]].map((queryKey) =>
        qc.invalidateQueries({ queryKey }),
      ),
    );
}

export function StockSheet({ row, onClose }: { row: StockRow | null; onClose: () => void }) {
  const product = row?.product;
  return (
    <Sheet
      open={row !== null}
      onOpenChange={(o) => !o && onClose()}
      title={product ? `${product.brand_name} ${product.strength}` : ""}
      description={product ? `${product.generic_name} · ${product.pack_size}` : undefined}
    >
      {product && <SheetBody key={product.id} product={product} />}
    </Sheet>
  );
}

function SheetBody({ product }: { product: Product }) {
  const [tab, setTab] = useState("batches");
  return (
    <Tabs
      value={tab}
      onValueChange={setTab}
      tabs={[
        { value: "batches", label: "Batches", icon: Boxes },
        { value: "moves", label: "Movements", icon: History },
      ]}
    >
      <TabPanel value="batches">
        <Batches product={product} />
      </TabPanel>
      <TabPanel value="moves">
        <Movements product={product} />
      </TabPanel>
    </Tabs>
  );
}

function Batches({ product }: { product: Product }) {
  const { can } = useSession();
  const canApprove = can("stock.approve");
  const [adding, setAdding] = useState(false);
  const [action, setAction] = useState<{ kind: "write_off" | "return"; batch: BatchOut } | null>(
    null,
  );
  const { data: batches, isLoading } = useQuery({
    queryKey: ["batches", product.id],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/inventory/products/{product_id}/batches", {
          params: { path: { product_id: product.id } },
        }),
      ),
  });

  const sellable = (batches ?? [])
    .filter((b) => b.expiry_status !== "expired")
    .reduce((sum, b) => sum + b.qty_on_hand, 0);

  return (
    <div className="space-y-4">
      <div className="glass-inset flex items-center justify-between rounded-2xl px-4 py-3">
        <div>
          <p className="text-[12px] font-medium uppercase tracking-wide text-slate-500">
            Sellable now
          </p>
          <p className="text-xl font-semibold tabular-nums text-slate-900">
            {formatQty(sellable, product.base_unit, product.units)}
          </p>
        </div>
        {canApprove && !adding && (
          <Button size="sm" icon={PackagePlus} onClick={() => setAdding(true)}>
            Opening stock
          </Button>
        )}
      </div>

      <AnimatePresence initial={false}>
        {adding && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="overflow-hidden"
          >
            <OpeningStockForm product={product} onDone={() => setAdding(false)} />
          </motion.div>
        )}
      </AnimatePresence>

      {!isLoading && !batches?.length && (
        <EmptyState icon={Boxes} title="No stock for this product">
          {canApprove
            ? "Add what is on the shelf today as opening stock. Later, confirmed supplier invoices add stock automatically."
            : "Stock is added when a pharmacist confirms a supplier invoice."}
        </EmptyState>
      )}

      <motion.ul variants={listContainer} initial="hidden" animate="show" className="space-y-2">
        {batches?.map((b) => {
          const badge = expiryBadge(b.expiry_status, b.days_to_expiry);
          return (
            <motion.li key={b.id} variants={listItem} className="glass-inset rounded-2xl px-4 py-3">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-mono text-[13px] font-medium text-slate-800">{b.batch_no}</p>
                  <p className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[13px] text-slate-500">
                    <CalendarClock className="size-3.5" />
                    Expires {formatExpiry(b.expiry_date)}
                    {badge && <Badge tone={badge.tone}>{badge.label}</Badge>}
                  </p>
                  <p className="mt-0.5 text-[12px] text-slate-400">
                    {b.supplier && `${b.supplier.name} · `}
                    {b.cost_price !== null &&
                      `cost ${formatPKR(b.cost_price)} / ${product.base_unit} · `}
                    received {formatDateTime(b.received_at)}
                  </p>
                </div>
                <div className="text-right">
                  <p className="font-semibold tabular-nums text-slate-900">
                    {formatQty(b.qty_on_hand, product.base_unit, product.units)}
                  </p>
                  {canApprove && (
                    <div className="mt-1.5 flex justify-end gap-1">
                      <Button
                        variant="ghost"
                        size="sm"
                        icon={Trash2}
                        onClick={() => setAction({ kind: "write_off", batch: b })}
                      >
                        Write off
                      </Button>
                      <Button
                        variant="ghost"
                        size="sm"
                        icon={PackageMinus}
                        onClick={() => setAction({ kind: "return", batch: b })}
                      >
                        Return
                      </Button>
                    </div>
                  )}
                </div>
              </div>
            </motion.li>
          );
        })}
      </motion.ul>

      <BatchActionDialog action={action} product={product} onClose={() => setAction(null)} />
    </div>
  );
}

function UnitSelect({
  value,
  onChange,
  product,
  id,
}: {
  value: string;
  onChange: (v: string) => void;
  product: Product;
  id?: string;
}) {
  return (
    <Select id={id} aria-label="Unit" value={value} onChange={(e) => onChange(e.target.value)}>
      <option value={product.base_unit}>{product.base_unit}</option>
      {product.units.map((u: UnitDef) => (
        <option key={u.name} value={u.name}>
          {u.name} ({u.factor})
        </option>
      ))}
    </Select>
  );
}

const tomorrow = () => {
  const d = new Date();
  d.setDate(d.getDate() + 1);
  return d.toISOString().slice(0, 10);
};

const openingSchema = z.object({
  batch_no: z.string().trim().min(1, "Enter the batch number from the pack.").max(60),
  expiry_date: z.string().min(1, "Enter the expiry date from the pack."),
  qty: z.string().regex(/^[1-9]\d{0,6}$/, "Enter a whole number above 0."),
  unit: z.string(),
  cost_price: z.string().regex(/^\d{1,10}(\.\d{1,2})?$/, "Enter an amount like 9.50."),
  supplier_id: z.string(),
  note: z.string().trim().max(500),
});
type OpeningValues = z.infer<typeof openingSchema>;

function OpeningStockForm({ product, onDone }: { product: Product; onDone: () => void }) {
  const invalidate = useInvalidateStock();
  const { can } = useSession();
  const { data: suppliers } = useQuery({
    queryKey: ["suppliers", { q: "", status: "active" }],
    queryFn: () =>
      unwrap(api.GET("/api/v1/suppliers", { params: { query: { status: "active" } } })),
    enabled: can("suppliers.manage"),
  });
  const form = useForm<OpeningValues>({
    resolver: zodResolver(openingSchema),
    defaultValues: {
      batch_no: "",
      expiry_date: "",
      qty: "",
      unit: product.units.at(-1)?.name ?? product.base_unit,
      cost_price: "",
      supplier_id: "",
      note: "",
    },
  });
  const { errors } = form.formState;
  const [qty, unit] = useWatch({ control: form.control, name: ["qty", "unit"] });
  const base = qty ? toBase(Number(qty), unit, product.base_unit, product.units) : 0;

  const save = useMutation({
    mutationFn: (v: OpeningValues) =>
      unwrap(
        api.POST("/api/v1/inventory/opening-stock", {
          body: {
            product_id: product.id,
            batch_no: v.batch_no,
            expiry_date: v.expiry_date,
            qty: Number(v.qty),
            unit: v.unit,
            cost_price: v.cost_price,
            supplier_id: v.supplier_id ? Number(v.supplier_id) : null,
            note: v.note || null,
          },
        }),
      ),
    onSuccess: async (b) => {
      await invalidate();
      toast.success("Stock added", {
        description: `Batch ${b.batch_no}: now ${formatQty(b.qty_on_hand, product.base_unit, product.units)}`,
      });
      onDone();
    },
    onError: (e) => {
      if (!(e instanceof ApiError)) return toast.error("Could not add stock.");
      const field = e.details[0]?.field as keyof OpeningValues | undefined;
      if (field && field in openingSchema.shape) form.setError(field, { message: e.message });
      else toast.error(e.message);
    },
  });

  return (
    <form
      noValidate
      onSubmit={form.handleSubmit((v) => save.mutate(v))}
      className="rounded-2xl border border-brand-200/70 bg-brand-50/40 p-4"
    >
      <div className="mb-3 flex items-center justify-between">
        <p className="text-sm font-medium text-slate-900">Add opening stock</p>
        <button
          type="button"
          onClick={onDone}
          aria-label="Close"
          className="grid size-7 place-items-center rounded-lg text-slate-400 hover:bg-white/70"
        >
          <X className="size-4" />
        </button>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Batch number" htmlFor="o-batch" error={errors.batch_no?.message}>
          <Input
            id="o-batch"
            className="font-mono uppercase"
            {...form.register("batch_no")}
            aria-invalid={!!errors.batch_no}
          />
        </Field>
        <Field label="Expiry date" htmlFor="o-exp" error={errors.expiry_date?.message}>
          <Input
            id="o-exp"
            type="date"
            min={tomorrow()}
            {...form.register("expiry_date")}
            aria-invalid={!!errors.expiry_date}
          />
        </Field>
        <Field
          label="Quantity"
          htmlFor="o-qty"
          error={errors.qty?.message}
          hint={base ? `= ${base} ${product.base_unit}` : undefined}
        >
          <div className="grid grid-cols-[1fr_8rem] gap-2">
            <Input
              id="o-qty"
              inputMode="numeric"
              {...form.register("qty")}
              aria-invalid={!!errors.qty}
            />
            <UnitSelect value={unit} onChange={(v) => form.setValue("unit", v)} product={product} />
          </div>
        </Field>
        <Field
          label={`Cost per ${product.base_unit} (Rs)`}
          htmlFor="o-cost"
          error={errors.cost_price?.message}
          hint="e.g. a box of 100 bought for Rs 950 = 9.50"
        >
          <Input
            id="o-cost"
            inputMode="decimal"
            {...form.register("cost_price")}
            aria-invalid={!!errors.cost_price}
          />
        </Field>
        {suppliers && (
          <Field label="Supplier (optional)" htmlFor="o-supplier">
            <Select id="o-supplier" {...form.register("supplier_id")}>
              <option value="">Not recorded</option>
              {suppliers.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <Field label="Note (optional)" htmlFor="o-note">
          <Input id="o-note" {...form.register("note")} />
        </Field>
      </div>
      <div className="mt-4 flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onDone}>
          Cancel
        </Button>
        <Button type="submit" size="sm" icon={PackagePlus} loading={save.isPending}>
          Add stock
        </Button>
      </div>
    </form>
  );
}

const actionSchema = z.object({
  qty: z.string().regex(/^[1-9]\d{0,6}$/, "Enter a whole number above 0."),
  unit: z.string(),
  reason: z.string().trim().min(3, "Explain why (at least 3 characters).").max(500),
  supplier_id: z.string(),
});
type ActionValues = z.infer<typeof actionSchema>;

function BatchActionDialog({
  action,
  product,
  onClose,
}: {
  action: { kind: "write_off" | "return"; batch: BatchOut } | null;
  product: Product;
  onClose: () => void;
}) {
  const invalidate = useInvalidateStock();
  const isReturn = action?.kind === "return";
  const { data: suppliers } = useQuery({
    queryKey: ["suppliers", { q: "", status: "active" }],
    queryFn: () =>
      unwrap(api.GET("/api/v1/suppliers", { params: { query: { status: "active" } } })),
    enabled: isReturn,
  });
  const form = useForm<ActionValues>({
    resolver: zodResolver(actionSchema),
    values: {
      qty: "",
      unit: product.base_unit,
      reason: action?.batch.expiry_status === "expired" ? "Expired" : "",
      supplier_id: action?.batch.supplier ? String(action.batch.supplier.id) : "",
    },
  });
  const { errors } = form.formState;
  const unit = useWatch({ control: form.control, name: "unit" });

  const save = useMutation({
    mutationFn: (v: ActionValues) => {
      if (!action) throw new Error("no batch");
      const path = { params: { path: { batch_id: action.batch.id } } };
      const body = { qty: Number(v.qty), unit: v.unit, reason: v.reason };
      return isReturn
        ? unwrap(
            api.POST("/api/v1/inventory/batches/{batch_id}/supplier-return", {
              ...path,
              body: { ...body, supplier_id: v.supplier_id ? Number(v.supplier_id) : null },
            }),
          )
        : unwrap(api.POST("/api/v1/inventory/batches/{batch_id}/write-off", { ...path, body }));
    },
    onSuccess: async (m) => {
      await invalidate();
      toast.success(isReturn ? "Returned to supplier" : "Written off", {
        description: `Batch ${m.batch_no} now has ${formatQty(m.qty_after, product.base_unit, product.units)}.`,
      });
      onClose();
    },
    onError: (e) => {
      if (!(e instanceof ApiError)) return toast.error("Could not save.");
      const field = e.details[0]?.field;
      if (field === "qty" || field === "reason" || field === "supplier_id") {
        form.setError(field, { message: e.message });
      } else toast.error(e.message);
    },
  });

  return (
    <Dialog
      open={action !== null}
      onOpenChange={(o) => !o && onClose()}
      title={isReturn ? "Return to supplier" : "Write off stock"}
      description={
        action
          ? `Batch ${action.batch.batch_no} · ${formatQty(action.batch.qty_on_hand, product.base_unit, product.units)} on hand. This is permanent and recorded in the ledger.`
          : ""
      }
      footer={
        <>
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button
            type="submit"
            form="batch-action"
            variant={isReturn ? "primary" : "danger"}
            icon={isReturn ? Truck : Trash2}
            loading={save.isPending}
          >
            {isReturn ? "Record return" : "Write off"}
          </Button>
        </>
      }
    >
      <form
        id="batch-action"
        noValidate
        className="space-y-4"
        onSubmit={form.handleSubmit((v) => save.mutate(v))}
      >
        <Field label="Quantity" htmlFor="a-qty" error={errors.qty?.message}>
          <div className="grid grid-cols-[1fr_8rem] gap-2">
            <Input
              id="a-qty"
              inputMode="numeric"
              autoFocus
              {...form.register("qty")}
              aria-invalid={!!errors.qty}
            />
            <UnitSelect value={unit} onChange={(v) => form.setValue("unit", v)} product={product} />
          </div>
        </Field>
        {isReturn && (
          <Field label="Supplier" htmlFor="a-supplier" error={errors.supplier_id?.message}>
            <Select id="a-supplier" {...form.register("supplier_id")}>
              <option value="">Choose supplier</option>
              {suppliers?.map((s) => (
                <option key={s.id} value={s.id}>
                  {s.name}
                </option>
              ))}
            </Select>
          </Field>
        )}
        <Field label="Reason" htmlFor="a-reason" error={errors.reason?.message}>
          <Textarea
            id="a-reason"
            rows={2}
            placeholder={isReturn ? "Recall, damaged in transit…" : "Expired, broken, damaged…"}
            {...form.register("reason")}
            aria-invalid={!!errors.reason}
          />
        </Field>
      </form>
    </Dialog>
  );
}

function Movements({ product }: { product: Product }) {
  const { can } = useSession();
  const { data, isLoading } = useQuery({
    queryKey: ["movements", { product_id: product.id }],
    queryFn: () =>
      unwrap(
        api.GET("/api/v1/inventory/movements", {
          params: { query: { product_id: product.id, limit: 50 } },
        }),
      ),
    enabled: can("stock.adjust"),
  });
  if (!can("stock.adjust")) {
    return <EmptyState icon={History} title="The ledger is visible to stock staff" />;
  }
  if (isLoading) return null;
  if (!data?.items.length) return <EmptyState icon={History} title="No movements yet" />;
  return (
    <ol className="space-y-2">
      {data.items.map((m, i) => {
        const meta = MOVEMENTS[m.type];
        return (
          <motion.li
            key={m.id}
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ delay: i * 0.02 }}
            className="glass-inset flex items-start justify-between gap-3 rounded-xl px-3.5 py-2.5"
          >
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                {meta && (
                  <Badge tone={meta.tone} icon={meta.icon}>
                    {meta.label}
                  </Badge>
                )}
                <span className="font-mono text-[12px] text-slate-500">{m.batch_no}</span>
              </div>
              {m.reason && <p className="mt-1 text-[13px] text-slate-600">{m.reason}</p>}
              <p className="mt-0.5 text-[12px] text-slate-400">
                {formatDateTime(m.at)}
                {m.user && ` · ${m.user}`}
              </p>
            </div>
            <div className="text-right">
              <p
                className={`font-semibold tabular-nums ${m.qty_delta > 0 ? "text-emerald-700" : "text-rose-700"}`}
              >
                {m.qty_delta > 0 ? "+" : "−"}
                {Math.abs(m.qty_delta)} {product.base_unit}
              </p>
              <p className="text-[12px] tabular-nums text-slate-400">balance {m.qty_after}</p>
            </div>
          </motion.li>
        );
      })}
    </ol>
  );
}
