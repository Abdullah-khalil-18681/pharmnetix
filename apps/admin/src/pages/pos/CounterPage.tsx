import { unwrap } from "@pharmnetix/api-client";
import {
  Badge,
  Button,
  cn,
  Dialog,
  EmptyState,
  GlassCard,
  Input,
  Select,
  toast,
} from "@pharmnetix/ui";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  CalendarClock,
  CirclePause,
  FileSignature,
  Layers,
  ListRestart,
  Minus,
  PackageX,
  Plus,
  ScanBarcode,
  Search,
  ShieldAlert,
  ShoppingCart,
  SlidersHorizontal,
  Trash2,
  TriangleAlert,
  X,
} from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import { formatPKR, formatRelative } from "@/lib/format";
import {
  addItem,
  type CartItem,
  type CartState,
  EMPTY_CART,
  fromHit,
  type HoldOut,
  itemsFromHold,
  posKeys,
  type QuoteLine,
  type SaleOut,
  type SearchHit,
  toCart,
} from "@/lib/pos";
import { formatQty } from "@/lib/units";
import { useDebounced } from "@/lib/useDebounced";
import { CheckoutDialog } from "./CheckoutDialog";
import { LineDialog } from "./LineDialog";
import { ReceiptDialog } from "./Receipt";

export function CounterPage() {
  const qc = useQueryClient();
  const [cart, setCart] = useState<CartState>(EMPTY_CART);
  const [editing, setEditing] = useState<CartItem | null>(null);
  const [paying, setPaying] = useState(false);
  const [heldOpen, setHeldOpen] = useState(false);
  const [sold, setSold] = useState<SaleOut | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const body = useMemo(() => JSON.stringify(toCart(cart)), [cart]);
  const debounced = useDebounced(body, 200);
  const quote = useQuery({
    queryKey: posKeys.quote(debounced),
    queryFn: () => unwrap(api.POST("/api/v1/pos/quote", { body: JSON.parse(debounced) })),
    enabled: cart.items.length > 0 && debounced === body,
    placeholderData: keepPreviousData,
  });
  const q = cart.items.length > 0 ? quote.data : undefined;
  const settled = q !== undefined && debounced === body && !quote.isFetching;
  const canPay = settled && q.problems.length === 0 && Number(q.total) >= 0;

  const { data: holds } = useQuery({
    queryKey: posKeys.holds,
    queryFn: () => unwrap(api.GET("/api/v1/pos/holds")),
  });

  const setItems = (fn: (items: CartItem[]) => CartItem[]) =>
    setCart((c) => ({ ...c, items: fn(c.items) }));

  const hold = useMutation({
    mutationFn: () =>
      unwrap(
        api.POST("/api/v1/pos/holds", {
          body: { label: cart.customer_name.trim() || null, cart: JSON.parse(body) },
        }),
      ),
    onSuccess: async () => {
      if (cart.hold_id) await dropHold(cart.hold_id);
      qc.invalidateQueries({ queryKey: posKeys.holds });
      setCart(EMPTY_CART);
      toast.success("Bill put on hold", { description: "Resume it from Held bills (F8)." });
      searchRef.current?.focus();
    },
    onError: (e) => toast.error(e.message),
  });

  const dropHold = (id: number) =>
    unwrap(api.DELETE("/api/v1/pos/holds/{hold_id}", { params: { path: { hold_id: id } } }));

  const resume = async (h: HoldOut) => {
    const lines = (h.cart as { lines?: { product_id: number }[] }).lines ?? [];
    const hits = await unwrap(
      api.GET("/api/v1/pos/products", {
        params: { query: { ids: lines.map((l) => l.product_id) } },
      }),
    );
    const c = h.cart as { bill_discount?: string; customer_name?: string | null };
    setCart({
      items: itemsFromHold(h.cart as never, new Map(hits.map((x) => [x.product_id, x]))),
      bill_discount: c.bill_discount && Number(c.bill_discount) > 0 ? String(c.bill_discount) : "",
      customer_name: c.customer_name ?? h.label ?? "",
      hold_id: h.id,
    });
    setHeldOpen(false);
  };

  // Keyboard: F2 search · F4 hold · F8 held bills · F9 pay · Esc clears the search.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "F2") {
        e.preventDefault();
        searchRef.current?.focus();
      } else if (e.key === "F4" && cart.items.length && !hold.isPending) {
        e.preventDefault();
        hold.mutate();
      } else if (e.key === "F8") {
        e.preventDefault();
        setHeldOpen(true);
      } else if (e.key === "F9" && canPay) {
        e.preventDefault();
        setPaying(true);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [cart.items.length, canPay, hold]);

  const onSold = (sale: SaleOut) => {
    setPaying(false);
    setSold(sale);
    setCart(EMPTY_CART);
    qc.invalidateQueries({ queryKey: ["pos"] });
    qc.invalidateQueries({ queryKey: ["stock"] });
  };

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_340px]">
      <div className="min-w-0 space-y-4">
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="glass grid size-11 place-items-center rounded-2xl text-brand-700">
              <ShoppingCart className="size-5" />
            </div>
            <div>
              <h1 className="text-xl font-semibold tracking-tight text-slate-900">Counter</h1>
              <p className="text-[13px] text-slate-500">
                Earliest-expiring stock is sold first. Never above MRP.
              </p>
            </div>
          </div>
          <Button variant="secondary" icon={ListRestart} onClick={() => setHeldOpen(true)}>
            Held bills
            {holds && holds.length > 0 && <Badge tone="brand">{holds.length}</Badge>}
            <Kbd>F8</Kbd>
          </Button>
        </div>

        <ProductSearch
          inputRef={searchRef}
          onPick={(hit) => {
            setItems((items) => addItem(items, fromHit(hit)));
          }}
        />

        <GlassCard className="overflow-hidden">
          {cart.items.length === 0 ? (
            <div className="p-6">
              <EmptyState icon={ScanBarcode} title="Scan a barcode or search to start a bill">
                Press <Kbd>F2</Kbd> to jump to search, <Kbd>↑</Kbd> <Kbd>↓</Kbd> to choose and{" "}
                <Kbd>Enter</Kbd> to add.
              </EmptyState>
            </div>
          ) : (
            <ul className="divide-y divide-slate-200/60">
              <AnimatePresence initial={false}>
                {cart.items.map((item, i) => (
                  <CartRow
                    key={item.key}
                    item={item}
                    line={q?.lines[i]}
                    stale={!settled}
                    onChange={(next) =>
                      setItems((items) => items.map((x) => (x.key === item.key ? next : x)))
                    }
                    onRemove={() => setItems((items) => items.filter((x) => x.key !== item.key))}
                    onOptions={() => setEditing(item)}
                  />
                ))}
              </AnimatePresence>
            </ul>
          )}
        </GlassCard>
      </div>

      <aside className="space-y-4 lg:sticky lg:top-6 lg:self-start">
        <GlassCard className="space-y-4 p-5">
          <Input
            aria-label="Customer name (optional)"
            placeholder="Customer name (optional)"
            value={cart.customer_name}
            maxLength={120}
            onChange={(e) => setCart((c) => ({ ...c, customer_name: e.target.value }))}
          />
          <dl className="space-y-2 text-sm">
            <SumRow label="Subtotal" value={q?.subtotal} />
            {q && Number(q.line_discounts) > 0 && (
              <SumRow label="Item discounts" value={q.line_discounts} negative />
            )}
            <div className="flex items-center justify-between gap-3">
              <dt className="text-slate-500">Bill discount</dt>
              <dd className="w-28">
                <Input
                  aria-label="Bill discount in rupees"
                  inputMode="decimal"
                  placeholder="0"
                  value={cart.bill_discount}
                  onChange={(e) => setCart((c) => ({ ...c, bill_discount: e.target.value }))}
                  className="h-8 text-right tabular-nums"
                />
              </dd>
            </div>
            {q && q.discount_percent > 0 && (
              <p
                className={cn(
                  "text-right text-[12px]",
                  q.discount_percent > q.max_discount_percent ? "text-amber-700" : "text-slate-400",
                )}
              >
                {q.discount_percent}% off · limit {q.max_discount_percent}%
              </p>
            )}
          </dl>
          <div className="border-t border-slate-200/70 pt-3">
            <p className="text-[12px] font-medium uppercase tracking-wide text-slate-500">Total</p>
            <motion.p
              key={q?.total ?? "0"}
              initial={{ opacity: 0.4, y: 3 }}
              animate={{ opacity: 1, y: 0 }}
              className={cn(
                "text-3xl font-semibold tracking-tight tabular-nums text-slate-900",
                !settled && cart.items.length > 0 && "text-slate-400",
              )}
            >
              {formatPKR(q?.total ?? "0")}
            </motion.p>
          </div>

          <AnimatePresence>
            {q && q.approval_needed.length > 0 && (
              <Notice tone="warning" icon={ShieldAlert}>
                Needs a pharmacist&apos;s approval at payment: {q.approval_needed.join("; ")}.
              </Notice>
            )}
            {q && cart.items.length > 0 && q.problems.length > 0 && settled && (
              <Notice tone="danger" icon={TriangleAlert}>
                Fix before payment: {q.problems.length} issue{q.problems.length > 1 ? "s" : ""} on
                the bill.
              </Notice>
            )}
          </AnimatePresence>

          <Button size="lg" className="w-full" disabled={!canPay} onClick={() => setPaying(true)}>
            Take payment <Kbd dark>F9</Kbd>
          </Button>
          <div className="grid grid-cols-2 gap-2">
            <Button
              variant="secondary"
              icon={CirclePause}
              disabled={!cart.items.length}
              loading={hold.isPending}
              onClick={() => hold.mutate()}
            >
              Hold <Kbd>F4</Kbd>
            </Button>
            <Button
              variant="ghost"
              icon={X}
              disabled={!cart.items.length}
              onClick={() => setCart(EMPTY_CART)}
            >
              Clear
            </Button>
          </div>
          {cart.hold_id && (
            <p className="text-center text-[12px] text-slate-500">Resumed from a held bill.</p>
          )}
        </GlassCard>
      </aside>

      <LineDialog
        item={editing}
        onClose={() => setEditing(null)}
        onSave={(next) => setItems((items) => items.map((x) => (x.key === next.key ? next : x)))}
      />
      {q && (
        <CheckoutDialog
          open={paying}
          cart={cart}
          quote={q}
          onClose={() => setPaying(false)}
          onSold={onSold}
        />
      )}
      <ReceiptDialog
        sale={sold}
        justSold
        onClose={() => {
          setSold(null);
          searchRef.current?.focus();
        }}
      />
      <HeldBills
        open={heldOpen}
        holds={holds ?? []}
        onClose={() => setHeldOpen(false)}
        onResume={(h) => resume(h).catch((e: Error) => toast.error(e.message))}
        onDrop={async (h) => {
          await dropHold(h.id);
          qc.invalidateQueries({ queryKey: posKeys.holds });
        }}
      />
    </div>
  );
}

// ---- search --------------------------------------------------------------------------------

function ProductSearch({
  inputRef,
  onPick,
}: {
  inputRef: React.RefObject<HTMLInputElement | null>;
  onPick: (hit: SearchHit) => void;
}) {
  const [text, setText] = useState("");
  const [active, setActive] = useState(0);
  const term = useDebounced(text.trim(), 150);
  const { data: hits, isFetching } = useQuery({
    queryKey: posKeys.search(term),
    queryFn: () =>
      unwrap(api.GET("/api/v1/pos/search", { params: { query: { q: term, limit: 8 } } })),
    enabled: term.length > 0,
    placeholderData: keepPreviousData,
  });
  const list = text.trim() && hits ? hits : [];
  const open = text.trim().length > 0;
  const current = Math.min(active, Math.max(list.length - 1, 0));

  useEffect(() => {
    inputRef.current?.focus();
  }, [inputRef]);

  const pick = (hit: SearchHit | undefined) => {
    if (!hit || hit.available <= 0) return;
    onPick(hit);
    setText("");
    setActive(0);
  };

  return (
    <div className="relative">
      <Input
        ref={inputRef}
        icon={Search}
        role="combobox"
        aria-expanded={open}
        aria-controls="pos-results"
        aria-label="Search medicine or scan barcode"
        placeholder="Search brand, generic or scan a barcode  (F2)"
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setActive(0);
        }}
        onKeyDown={(e) => {
          if (e.key === "ArrowDown") {
            e.preventDefault();
            setActive((a) => Math.min(a + 1, list.length - 1));
          } else if (e.key === "ArrowUp") {
            e.preventDefault();
            setActive((a) => Math.max(a - 1, 0));
          } else if (e.key === "Enter") {
            e.preventDefault();
            if (term === text.trim()) pick(list[current]);
          } else if (e.key === "Escape") {
            setText("");
          }
        }}
        className="h-12 text-[15px]"
      />
      <AnimatePresence>
        {open && (
          <motion.ul
            id="pos-results"
            role="listbox"
            initial={{ opacity: 0, y: -4 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.15 }}
            className="glass-strong absolute inset-x-0 top-full z-30 mt-2 max-h-[60vh] overflow-y-auto rounded-2xl p-1.5"
          >
            {list.length === 0 && (
              <li className="px-3 py-4 text-center text-sm text-slate-500">
                {isFetching || term !== text.trim() ? "Searching…" : "No product found."}
              </li>
            )}
            {list.map((hit, i) => {
              const out = hit.available <= 0;
              const unit = hit.units.find((u) => u.unit === fromHit(hit).unit);
              return (
                <li
                  key={hit.product_id}
                  role="option"
                  aria-selected={i === current}
                  aria-disabled={out}
                  onMouseEnter={() => setActive(i)}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    pick(hit);
                  }}
                  className={cn(
                    "flex cursor-pointer items-center gap-3 rounded-xl px-3 py-2.5",
                    i === current && "bg-brand-50/90",
                    out && "cursor-not-allowed opacity-55",
                  )}
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate font-medium text-slate-900">
                      {hit.brand_name} <span className="text-slate-500">{hit.strength}</span>
                    </p>
                    <p className="truncate text-[12px] text-slate-500">
                      {hit.generic_name} · {hit.dosage_form} · {hit.pack_size}
                    </p>
                  </div>
                  <div className="flex shrink-0 flex-wrap justify-end gap-1">
                    {hit.is_controlled && (
                      <Badge tone="danger" icon={ShieldAlert}>
                        Controlled
                      </Badge>
                    )}
                    {!hit.is_controlled && hit.requires_prescription && (
                      <Badge tone="info" icon={FileSignature}>
                        Rx
                      </Badge>
                    )}
                    {hit.near_expiry && !out && (
                      <Badge tone="warning" icon={CalendarClock}>
                        {hit.days_to_expiry}d
                      </Badge>
                    )}
                    {out && (
                      <Badge tone="neutral" icon={PackageX}>
                        Out of stock
                      </Badge>
                    )}
                  </div>
                  <div className="w-32 shrink-0 text-right">
                    <p className="font-medium tabular-nums text-slate-900">
                      {formatPKR(unit?.price)}
                      <span className="text-[12px] font-normal text-slate-500"> /{unit?.unit}</span>
                    </p>
                    <p className="text-[12px] text-slate-500">
                      {formatQty(
                        hit.available,
                        hit.base_unit,
                        hit.units
                          .filter((u) => u.factor > 1)
                          .map((u) => ({ name: u.unit, factor: u.factor })),
                      )}
                    </p>
                  </div>
                </li>
              );
            })}
          </motion.ul>
        )}
      </AnimatePresence>
    </div>
  );
}

// ---- cart ----------------------------------------------------------------------------------

function CartRow({
  item,
  line,
  stale,
  onChange,
  onRemove,
  onOptions,
}: {
  item: CartItem;
  line: QuoteLine | undefined;
  stale: boolean;
  onChange: (item: CartItem) => void;
  onRemove: () => void;
  onOptions: () => void;
}) {
  const unit = item.units.find((u) => u.unit === item.unit);
  const setQty = (qty: number) => onChange({ ...item, qty: Math.max(1, Math.min(qty, 100000)) });
  const extras = Boolean(Number(item.discount) || item.batch_id || item.prescription);
  return (
    <motion.li
      layout
      initial={{ opacity: 0, height: 0 }}
      animate={{ opacity: 1, height: "auto" }}
      exit={{ opacity: 0, height: 0 }}
      transition={{ duration: 0.2 }}
      className="overflow-hidden"
    >
      <div className="flex flex-wrap items-center gap-3 px-4 py-3">
        <div className="min-w-44 flex-1">
          <p className="font-medium text-slate-900">{item.name}</p>
          <div className="mt-0.5 flex flex-wrap gap-1">
            {item.is_controlled && (
              <Badge tone={item.prescription ? "neutral" : "danger"} icon={ShieldAlert}>
                {item.prescription ? "Rx recorded" : "Controlled: add Rx"}
              </Badge>
            )}
            {!item.is_controlled && item.requires_prescription && (
              <Badge tone="info" icon={FileSignature}>
                Check prescription
              </Badge>
            )}
            {item.batch_id && (
              <Badge tone="warning" icon={Layers}>
                Batch chosen
              </Badge>
            )}
          </div>
        </div>
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            icon={Minus}
            aria-label="One less"
            disabled={item.qty <= 1}
            onClick={() => setQty(item.qty - 1)}
          />
          <Input
            aria-label={`Quantity of ${item.name}`}
            inputMode="numeric"
            value={String(item.qty)}
            onChange={(e) => {
              const n = Number(e.target.value.replace(/\D/g, ""));
              if (n > 0) setQty(n);
            }}
            className="h-9 w-14 text-center tabular-nums"
          />
          <Button
            variant="ghost"
            size="icon"
            icon={Plus}
            aria-label="One more"
            onClick={() => setQty(item.qty + 1)}
          />
        </div>
        <Select
          aria-label="Unit"
          value={item.unit}
          onChange={(e) => onChange({ ...item, unit: e.target.value, batch_id: null })}
          className="h-9 w-28"
        >
          {item.units.map((u) => (
            <option key={u.unit} value={u.unit}>
              {u.unit}
            </option>
          ))}
        </Select>
        <div className="w-28 text-right">
          <p className={cn("font-semibold tabular-nums text-slate-900", stale && "text-slate-400")}>
            {formatPKR(line?.line_total ?? null)}
          </p>
          <p className="text-[12px] tabular-nums text-slate-500">
            {formatPKR(unit?.price)} each
            {Number(item.discount) > 0 && ` · −${item.discount}`}
          </p>
        </div>
        <div className="flex">
          <Button
            variant="ghost"
            size="icon"
            icon={SlidersHorizontal}
            aria-label="Discount, batch and prescription"
            className={cn(extras && "text-brand-700")}
            onClick={onOptions}
          />
          <Button
            variant="ghost"
            size="icon"
            icon={Trash2}
            aria-label="Remove"
            onClick={onRemove}
          />
        </div>
      </div>
      {line &&
      !stale &&
      (line.allocations.length > 0 || line.problems.length || line.warnings.length) ? (
        <div className="space-y-1 px-4 pb-3 text-[12px]">
          {line.allocations.length > 0 && (
            <p className="text-slate-500">
              {line.allocations
                .map(
                  (a) =>
                    `Batch ${a.batch_no} · exp ${a.expiry_date} · ${a.base_qty} ${item.base_unit}`,
                )
                .join("  |  ")}
            </p>
          )}
          {line.problems.map((p) => (
            <p key={p} className="flex items-center gap-1.5 text-rose-700">
              <TriangleAlert className="size-3.5" /> {p}
            </p>
          ))}
          {line.warnings.map((w) => (
            <p key={w} className="flex items-center gap-1.5 text-amber-700">
              <CalendarClock className="size-3.5" /> {w}
            </p>
          ))}
        </div>
      ) : null}
    </motion.li>
  );
}

// ---- held bills ----------------------------------------------------------------------------

function HeldBills({
  open,
  holds,
  onClose,
  onResume,
  onDrop,
}: {
  open: boolean;
  holds: HoldOut[];
  onClose: () => void;
  onResume: (h: HoldOut) => void;
  onDrop: (h: HoldOut) => void;
}) {
  return (
    <Dialog
      open={open}
      onOpenChange={(o) => !o && onClose()}
      title="Held bills"
      description="Bills you parked to serve someone else. Resuming re-checks prices and stock."
      className="max-w-lg"
    >
      {holds.length === 0 ? (
        <EmptyState icon={CirclePause} title="No bills on hold">
          Press <Kbd>F4</Kbd> on the counter to park a bill.
        </EmptyState>
      ) : (
        <ul className="space-y-2">
          {holds.map((h) => {
            const n = ((h.cart as { lines?: unknown[] }).lines ?? []).length;
            return (
              <li key={h.id} className="glass-inset flex items-center gap-3 rounded-xl px-3 py-2.5">
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium text-slate-900">
                    {h.label || `Bill #${h.id}`}
                  </p>
                  <p className="text-[12px] text-slate-500">
                    {n} item{n === 1 ? "" : "s"} · {formatRelative(h.created_at)}
                  </p>
                </div>
                <Button size="sm" onClick={() => onResume(h)}>
                  Resume
                </Button>
                <Button
                  variant="ghost"
                  size="icon"
                  icon={Trash2}
                  aria-label="Discard held bill"
                  onClick={() => onDrop(h)}
                />
              </li>
            );
          })}
        </ul>
      )}
    </Dialog>
  );
}

// ---- bits ----------------------------------------------------------------------------------

function SumRow({ label, value, negative }: { label: string; value?: string; negative?: boolean }) {
  return (
    <div className="flex justify-between">
      <dt className="text-slate-500">{label}</dt>
      <dd className="tabular-nums text-slate-800">
        {negative ? "−" : ""}
        {formatPKR(value ?? "0")}
      </dd>
    </div>
  );
}

function Notice({
  tone,
  icon: Icon,
  children,
}: {
  tone: "warning" | "danger";
  icon: typeof ShieldAlert;
  children: React.ReactNode;
}) {
  return (
    <motion.p
      initial={{ opacity: 0, height: 0 }}
      animate={{ opacity: 1, height: "auto" }}
      exit={{ opacity: 0, height: 0 }}
      className={cn(
        "flex gap-2 rounded-xl border px-3 py-2 text-[13px]",
        tone === "warning"
          ? "border-amber-200/80 bg-amber-50/80 text-amber-900"
          : "border-rose-200/80 bg-rose-50/80 text-rose-700",
      )}
    >
      <Icon className="mt-0.5 size-4 shrink-0" />
      <span>{children}</span>
    </motion.p>
  );
}

export function Kbd({ children, dark }: { children: React.ReactNode; dark?: boolean }) {
  return (
    <kbd
      className={cn(
        "rounded-md border px-1.5 py-px font-mono text-[11px] leading-4",
        dark
          ? "border-white/30 bg-white/15 text-white"
          : "border-slate-200 bg-white/70 text-slate-500",
      )}
    >
      {children}
    </kbd>
  );
}
